from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from drf_spectacular.utils import extend_schema
from collections import defaultdict

from .models import Transaction
from payments.models import DepositRequest, WithdrawalRequest
from matches.models import Bet


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class TransactionHistoryView(APIView):
    permission_classes = [IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    @extend_schema(
        parameters=[
            {
                "name": "type",
                "required": False,
                "in": "query",
                "description": "Filter by type: deposit, withdrawal, bet_placed, bet_won, bet_lost, bet_refund",
                "schema": {"type": "string"}
            }
        ]
    )
    def get(self, request):
        user = request.user
        type_filter = request.query_params.get('type', None)

        activities = []

        # =====================================================
        # 1. DEPOSITS (unchanged)
        # =====================================================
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
            })

        # =====================================================
        # 2. WITHDRAWALS (unchanged)
        # =====================================================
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
            })

        # =====================================================
        # 3. BET ACTIVITIES (ONE per bet)
        # =====================================================
        bet_types = ['bet_placed', 'bet_won', 'bet_lost', 'bet_refund']

        # Get all bet-related transactions for this user
        bet_transactions = Transaction.objects.filter(
            user=user,
            type__in=bet_types
        ).order_by('created_at')  # oldest first so we can pick placement time

        # Group transactions by bet_id (reference)
        bet_txn_map = defaultdict(list)
        for txn in bet_transactions:
            if txn.reference and txn.reference.isdigit():
                bet_txn_map[int(txn.reference)].append(txn)

        # Fetch all related bets in one query
        bet_ids = list(bet_txn_map.keys())
        bets = Bet.objects.filter(id__in=bet_ids).select_related('match')
        bets_map = {bet.id: bet for bet in bets}

        for bet_id, txns in bet_txn_map.items():
            bet = bets_map.get(bet_id)
            if not bet:
                continue

            # Find the original placement transaction
            placement_txn = next((t for t in txns if t.type == 'bet_placed'), None)
            if not placement_txn:
                # Fallback: use the earliest transaction
                placement_txn = txns[0]

            # Decide final type & status based on current Bet status
            if bet.status == 'pending':
                final_type = 'bet_placed'
                final_status = 'pending'
                description = placement_txn.description or f"Bet placed on {bet.match.title}"
                amount = str(placement_txn.amount)
                balance_after = str(placement_txn.balance_after)
            elif bet.status == 'won':
                final_type = 'bet_won'
                final_status = 'completed'
                # Prefer the settlement transaction for amount & balance
                win_txn = next((t for t in txns if t.type == 'bet_won'), None)
                amount = str(win_txn.amount) if win_txn else str(bet.potential_payout)
                balance_after = str(win_txn.balance_after) if win_txn else None
                description = f"Won bet on {bet.match.title}"
            elif bet.status == 'lost':
                final_type = 'bet_lost'
                final_status = 'completed'
                amount = str(placement_txn.amount)
                balance_after = str(placement_txn.balance_after)
                description = f"Lost bet on {bet.match.title}"
            elif bet.status in ['refunded', 'cancelled']:
                final_type = 'bet_refund'
                final_status = 'completed'
                refund_txn = next((t for t in txns if t.type == 'bet_refund'), None)
                amount = str(refund_txn.amount) if refund_txn else str(bet.stake)
                balance_after = str(refund_txn.balance_after) if refund_txn else None
                description = f"Bet refunded on {bet.match.title}"
            else:
                continue

            # Selected team name
            selected_team = (
                bet.match.option_a if bet.chosen_option == 'option_a'
                else bet.match.option_b
            )

            activities.append({
                "id": f"transaction_{placement_txn.id}",  # stable ID from placement
                "type": final_type,
                "amount": amount,
                "status": final_status,
                "balance_after": balance_after,
                "reference": str(bet.id),
                "description": description,
                "created_at": placement_txn.created_at,  # original placement time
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

        # =====================================================
        # FILTER + SORT + PAGINATE
        # =====================================================
        if type_filter:
            activities = [a for a in activities if a['type'] == type_filter]

        # Sort by original activity time (newest first)
        activities.sort(key=lambda x: x['created_at'], reverse=True)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(activities, request)

        return paginator.get_paginated_response({
            "success": True,
            "transactions": page
        })