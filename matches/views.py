from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from drf_spectacular.utils import extend_schema
from decimal import Decimal

from .models import Match, Bet
from .serializers import MatchSerializer, PlaceBetSerializer, BetSerializer
from wallet.models import Transaction


class MatchListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MatchSerializer(many=True)})
    def get(self, request):
        status_filter = request.query_params.get('status', None)

        matches = Match.objects.all().order_by('start_time')

        if status_filter in ['upcoming', 'live', 'completed', 'cancelled']:
            matches = matches.filter(status=status_filter)
        else:
            # Default: show only upcoming + live
            matches = matches.filter(status__in=['upcoming', 'live'])

        serializer = MatchSerializer(matches, many=True)
        return Response({
            'success': True,
            'matches': serializer.data
        })


class PlaceBetView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PlaceBetSerializer, responses={200: dict})
    def post(self, request):
        serializer = PlaceBetSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        match_id = serializer.validated_data['match_id']
        chosen_option = serializer.validated_data['chosen_option']
        stake = serializer.validated_data['stake']

        user = request.user

        # Validations
        if stake <= 0:
            return Response({'success': False, 'message': 'Stake must be greater than 0'}, status=400)

        if user.wallet_balance < stake:
            return Response({'success': False, 'message': 'Insufficient wallet balance'}, status=400)

        try:
            match = Match.objects.get(id=match_id)
        except Match.DoesNotExist:
            return Response({'success': False, 'message': 'Match not found'}, status=404)

        if match.status not in ['upcoming', 'live']:
            return Response({'success': False, 'message': 'Betting is closed for this match'}, status=400)

        # Get correct odds
        odds = match.odds_a if chosen_option == 'option_a' else match.odds_b
        potential_payout = stake * odds

        # Place bet + deduct money (atomic)
        with transaction.atomic():
            user.wallet_balance -= stake
            user.save(update_fields=['wallet_balance'])

            bet = Bet.objects.create(
                user=user,
                match=match,
                chosen_option=chosen_option,
                stake=stake,
                odds=odds,
                potential_payout=potential_payout
            )

            Transaction.objects.create(
                user=user,
                type='bet_placed',
                amount=stake,
                balance_after=user.wallet_balance,
                reference=str(bet.id),
                description=f"Bet placed on {match.title}"
            )

        return Response({
            'success': True,
            'message': 'Bet placed successfully',
            'bet': BetSerializer(bet).data,
            'new_balance': user.wallet_balance
        }, status=status.HTTP_201_CREATED)


class MyBetsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: BetSerializer(many=True)})
    def get(self, request):
        bets = Bet.objects.filter(user=request.user).select_related('match')
        serializer = BetSerializer(bets, many=True)
        return Response({
            'success': True,
            'bets': serializer.data
        })