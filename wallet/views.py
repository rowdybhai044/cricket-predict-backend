from django.contrib.auth import base_user
import uuid

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework import serializers
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes
from django.db import transaction as db_transaction
from collections import defaultdict
from decimal import Decimal

from .models import Transaction
from payments.models import DepositRequest, WithdrawalRequest
from matches.models import Bet
from matches.permissions import IsAdminUser
from users.models import User


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50

    def get_paginated_response(self, data):
        return Response({
            'success': True,
            'message': 'Transactions fetched successfully.',
            'count': self.page.paginator.count,
            'next': self.get_next_link(),
            'previous': self.get_previous_link(),
            'results': data
        })


# ==================== SERIALIZER ====================

class AdminWalletAdjustmentSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    direction = serializers.ChoiceField(choices=['credit', 'debit'])
    description = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True
    )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Amount must be greater than zero."
            )
        return value


class AdminWalletAdjustmentView(APIView):
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(
        request=AdminWalletAdjustmentSerializer,
        responses={200: dict}
    )
    def post(self, request):
        serializer = AdminWalletAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_id = serializer.validated_data['user_id']
        amount = serializer.validated_data['amount']
        direction = serializer.validated_data['direction']

        description = (
            serializer.validated_data.get('description')
            or f"Manual wallet {direction} by admin"
        )

        with db_transaction.atomic():

            try:
                user = User.objects.select_for_update().get(id=user_id)
            except User.DoesNotExist:
                raise ValidationError({
                    "user_id": ["User not found."]
                })

            if direction == 'credit':
                user.wallet_balance += amount

            else:
                if user.wallet_balance < amount:
                    raise ValidationError({
                        "amount": ["Insufficient wallet balance."]
                    })

                user.wallet_balance -= amount

            user.save(update_fields=['wallet_balance'])

            txn = Transaction.objects.create(
                user=user,
                type='adjustment',
                direction=direction,
                amount=amount,
                balance_after=user.wallet_balance,
                reference=f"ADMIN-ADJ-{uuid.uuid4().hex[:12].upper()}",
                description=description
            )

        return Response({
            "success": True,
            "message": f"Wallet {direction}ed successfully",
            "wallet_balance": str(user.wallet_balance),
            "transaction": {
                "id": txn.id,
                "type": txn.type,
                "direction": txn.direction,
                "amount": str(txn.amount),
                "balance_after": str(txn.balance_after),
                "reference": txn.reference,
                "description": txn.description,
                "created_at": txn.created_at,
            }
        })
      

# ==================== USER ACTIVITY API ====================

class TransactionHistoryView(APIView):
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name='type',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description=(
                    'Filter by type: deposit, withdrawal, withdrawal_refund, '
                    'bet_placed, bet_won, bet_lost, bet_refund, adjustment'
                )
            ),
            OpenApiParameter(
                name='page',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False
            ),
            OpenApiParameter(
                name='page_size',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False
            ),
        ]
    )
    def get(self, request):
        user = request.user
        type_filter = request.query_params.get('type', None)

        activities = []

        # ========== 1. DEPOSITS ==========
        deposits = DepositRequest.objects.filter(user=user).order_by('-created_at')
        for dep in deposits:
            activities.append({
                "id": f"deposit_{dep.id}",
                "type": "deposit",
                "amount": str(dep.amount),
                "status": dep.status,
                "method": "upi",
                "balance_after": None,
                "reference": dep.utr,
                "description": f"Deposit request {'submitted' if dep.status == 'pending' else dep.status}",
                "admin_note": dep.admin_note or "",
                "created_at": dep.created_at,
                "processed_at": dep.processed_at,
                "direction": "credit" if dep.status == "approved" else None,
            })

        # ========== 2. WITHDRAWALS ==========
        withdrawals = WithdrawalRequest.objects.filter(user=user).order_by('-created_at')
        for wd in withdrawals:
            status = "approved" if wd.status == "paid" else wd.status
            account_number = wd.account_number
            if account_number and len(account_number) > 4:
                account_number = "*" * (len(account_number) - 4) + account_number[-4:]

            activities.append({
                "id": f"withdrawal_{wd.id}",
                "type": "withdrawal",
                "amount": str(wd.amount),
                "status": status,
                "method": wd.method,
                "upi_id": wd.upi_id or "",
                "bank_name": wd.bank_name or "",
                "account_number": account_number or "",
                "ifsc_code": wd.ifsc_code or "",
                "account_holder_name": wd.account_holder_name or "",
                "balance_after": None,
                "reference": str(wd.id),
                "description": f"Withdrawal request {'submitted' if wd.status == 'pending' else status}",
                "admin_note": wd.admin_note or "",
                "created_at": wd.created_at,
                "processed_at": wd.processed_at,
                "direction": "debit",
            })

        # ========== 3. WITHDRAWAL REFUNDS ==========
        refund_txns = Transaction.objects.filter(
            user=user,
            type='withdrawal_refund'
        ).order_by('-created_at')

        for txn in refund_txns:
            activities.append({
                "id": f"transaction_{txn.id}",
                "type": "withdrawal_refund",
                "amount": str(txn.amount),
                "status": "completed",
                "balance_after": str(txn.balance_after),
                "reference": txn.reference,
                "description": txn.description,
                "created_at": txn.created_at,
                "direction": "credit",
            })

        # ========== 4. BET ACTIVITIES (ONE per bet) ==========
        bet_types = ['bet_placed', 'bet_won', 'bet_lost', 'bet_refund']
        bet_transactions = Transaction.objects.filter(
            user=user,
            type__in=bet_types
        ).order_by('created_at')

        bet_txn_map = defaultdict(list)
        for txn in bet_transactions:
            if txn.reference and txn.reference.isdigit():
                bet_txn_map[int(txn.reference)].append(txn)

        bet_ids = list(bet_txn_map.keys())
        bets = Bet.objects.filter(id__in=bet_ids).select_related('match')
        bets_map = {bet.id: bet for bet in bets}

        for bet_id, txns in bet_txn_map.items():
            bet = bets_map.get(bet_id)
            if not bet:
                continue

            placement_txn = next((t for t in txns if t.type == 'bet_placed'), None) or txns[0]

            if bet.status == 'pending':
                final_type = 'bet_placed'
                final_status = 'pending'
                description = placement_txn.description or f"Bet placed on {bet.match.title}"
                amount = str(placement_txn.amount)
                balance_after = str(placement_txn.balance_after)
                direction = "debit"
            elif bet.status == 'won':
                final_type = 'bet_won'
                final_status = 'completed'
                win_txn = next((t for t in txns if t.type == 'bet_won'), None)
                amount = str(win_txn.amount) if win_txn else str(bet.potential_payout)
                balance_after = str(win_txn.balance_after) if win_txn else None
                description = f"Won bet on {bet.match.title}"
                direction = "credit"
            elif bet.status == 'lost':
                final_type = 'bet_lost'
                final_status = 'completed'
                amount = str(placement_txn.amount)
                balance_after = str(placement_txn.balance_after)
                description = f"Lost bet on {bet.match.title}"
                direction = "debit"
            elif bet.status in ['refunded', 'cancelled']:
                final_type = 'bet_refund'
                final_status = 'completed'
                refund_txn = next((t for t in txns if t.type == 'bet_refund'), None)
                amount = str(refund_txn.amount) if refund_txn else str(bet.stake)
                balance_after = str(refund_txn.balance_after) if refund_txn else None
                description = f"Bet refunded on {bet.match.title}"
                direction = "credit"
            else:
                continue

            selected_team = (
                bet.match.option_a if bet.chosen_option == 'option_a'
                else bet.match.option_b
            )

            activities.append({
                "id": f"transaction_{placement_txn.id}",
                "type": final_type,
                "amount": amount,
                "status": final_status,
                "balance_after": balance_after,
                "reference": str(bet.id),
                "description": description,
                "created_at": placement_txn.created_at,
                "direction": direction,
                "bet": {
                    "id": bet.id,
                    "chosen_option": bet.chosen_option,
                    "selected_team": selected_team,
                    "stake": str(bet.stake),
                    "odds": str(bet.odds),
                    "potential_payout": str(bet.potential_payout),
                    "status": bet.status,
                },
                "match": {
                    "id": bet.match.id,
                    "title": bet.match.title,
                    "league_name": bet.match.league_name,
                    "game_type": bet.match.game_type,
                    "team_a": bet.match.team_a,
                    "team_b": bet.match.team_b,
                    "status": bet.match.status,
                    "winner": bet.match.winner,
                }
            })

        # ========== 5. ADJUSTMENTS (Manual Admin Credit / Debit) ==========
        adjustments = Transaction.objects.filter(
            user=user, type='adjustment'
        ).order_by('-created_at')

        for txn in adjustments:
            activities.append({
                "id": f"transaction_{txn.id}",
                "type": "adjustment",
                "amount": str(txn.amount),
                "status": "completed",
                "balance_after": str(txn.balance_after),
                "reference": txn.reference,
                "description": txn.description,
                "created_at": txn.created_at,
                "direction": txn.direction,         # ← Now comes from database
            })

        # ========== FILTER + SORT + PAGINATE ==========
        if type_filter:
            activities = [a for a in activities if a['type'] == type_filter]

        activities.sort(key=lambda x: x['created_at'], reverse=True)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(activities, request)

        return paginator.get_paginated_response(page)

        