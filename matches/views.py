from re import match
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from django.db import transaction
from drf_spectacular.utils import extend_schema
from decimal import Decimal

from .models import Match, Bet
from .serializers import MatchSerializer, PlaceBetSerializer, BetSerializer
from wallet.models import Transaction

from .permissions import IsAdminUser
from .serializers import AdminMatchSerializer, AdminCreateMatchSerializer

class MatchListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MatchSerializer(many=True)})
    def get(self, request):
        status_filter = request.query_params.get('status', None)

        matches = Match.objects.all().order_by('start_time')

        # Auto-update status based on time for each match
        for match in matches:
            match.update_status_based_on_time()

        # Apply filter after updating
        if status_filter in ['LIVE', 'BET_CLOSED', 'COMPLETED', 'CANCELLED']:
            matches = matches.filter(status=status_filter)
        else:
            # Default: show LIVE + BET_CLOSED
            matches = matches.filter(status__in=['LIVE', 'BET_CLOSED'])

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
        serializer.is_valid(raise_exception=True)

        match_id = serializer.validated_data['match_id']
        chosen_option = serializer.validated_data['chosen_option']
        stake = serializer.validated_data['stake']
        user = request.user

        if stake <= 0:
            raise ValidationError({"stake": ["Stake must be greater than 0"]})

        if user.wallet_balance < stake:
            raise ValidationError({"detail": ["Insufficient wallet balance"]})

        try:
            match = Match.objects.get(id=match_id)
        except Match.DoesNotExist:
            raise ValidationError({"match_id": ["Match not found"]})

        # Update status based on time first
        match.update_status_based_on_time()

        if match.status != 'LIVE':
            raise ValidationError({"detail": ["Betting is closed for this match"]})

        from django.utils import timezone
        if match.bet_close_time and timezone.now() > match.bet_close_time:
            raise ValidationError({"detail": ["Betting time is over for this match"]})

        odds = match.odds_a if chosen_option == 'option_a' else match.odds_b
        potential_payout = stake * odds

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
            'new_balance': str(user.wallet_balance)
        }, status=status.HTTP_201_CREATED)


class MyBetsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            {
                "name": "status",
                "required": False,
                "in": "query",
                "description": "Filter by bet status (pending, won, lost, cancelled, refunded)",
                "schema": {"type": "string"}
            }
        ],
        responses={200: BetSerializer(many=True)}
    )
    def get(self, request):
        status_filter = request.query_params.get('status', None)

        bets = Bet.objects.filter(user=request.user).select_related('match')

        if status_filter in ['pending', 'won', 'lost', 'cancelled', 'refunded']:
            bets = bets.filter(status=status_filter)

        serializer = BetSerializer(bets, many=True)
        return Response({
            'success': True,
            'bets': serializer.data
        })


class AdminMatchListCreateView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        responses={200: AdminMatchSerializer(many=True)},
        description="List all matches (Admin only)"
    )
    def get(self, request):
        matches = Match.objects.all().order_by('-start_time')
        for match in matches:
            match.update_status_based_on_time()
        serializer = AdminMatchSerializer(matches, many=True)
        return Response({
            'success': True,
            'matches': serializer.data
        })

    @extend_schema(
        request=AdminCreateMatchSerializer,
        responses={201: AdminMatchSerializer},
        description="Create a new match (Admin only)"
    )
    def post(self, request):
        serializer = AdminCreateMatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        match = serializer.save(
            created_by=request.user,
            status='LIVE'
        )

        return Response({
            'success': True,
            'message': 'Match created successfully',
            'match': AdminMatchSerializer(match).data
        }, status=status.HTTP_201_CREATED)


class AdminMatchDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get_object(self, pk):
        try:
            return Match.objects.get(pk=pk)
        except Match.DoesNotExist:
            raise ValidationError({"detail": ["Match not found"]})

    @extend_schema(
        responses={200: AdminMatchSerializer},
        description="Get single match details (Admin only)"
    )
    def get(self, request, pk):
        match = self.get_object(pk)
        match.update_status_based_on_time()
        serializer = AdminMatchSerializer(match)
        return Response({
            'success': True,
            'match': serializer.data
        })

    @extend_schema(
        request=AdminCreateMatchSerializer,
        responses={200: AdminMatchSerializer},
        description="Update a match (Admin only)"
    )
    def put(self, request, pk):
        match = self.get_object(pk)
        serializer = AdminCreateMatchSerializer(match, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        match.refresh_from_db()

        return Response({
            'success': True,
            'message': 'Match updated successfully',
            'match': AdminMatchSerializer(match).data
        })

    @extend_schema(
        responses={200: dict},
        description="Delete a match (Admin only)"
    )
    def delete(self, request, pk):
        match = self.get_object(pk)
        match.delete()
        return Response({
            'success': True,
            'message': 'Match deleted successfully'
        })


class AdminMatchListView(APIView):
    """
    Admin only - Get matches with status filter
    Example: /api/matches/admin/list/?status=LIVE
    """
    permission_classes = [IsAdminUser]

    @extend_schema(
        parameters=[
            {
                "name": "status",
                "required": False,
                "in": "query",
                "description": "Filter by status: LIVE, BET_CLOSED, COMPLETED, CANCELLED",
                "schema": {"type": "string"}
            }
        ],
        responses={200: AdminMatchSerializer(many=True)}
    )
    def get(self, request):
        status_filter = request.query_params.get('status', None)

        matches = Match.objects.all().order_by('-start_time')

        # Auto update status based on time
        for match in matches:
            match.update_status_based_on_time()

        if status_filter in ['LIVE', 'BET_CLOSED', 'COMPLETED', 'CANCELLED']:
            matches = matches.filter(status=status_filter)

        serializer = AdminMatchSerializer(matches, many=True)
        return Response({
            'success': True,
            'matches': serializer.data
        })


class UserLiveMatchesView(APIView):
    """
    User only - Returns only LIVE matches
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MatchSerializer(many=True)})
    def get(self, request):
        matches = Match.objects.all().order_by('start_time')

        # Auto update status
        for match in matches:
            match.update_status_based_on_time()

        # Only LIVE matches
        matches = matches.filter(status='LIVE')

        serializer = MatchSerializer(matches, many=True)
        return Response({
            'success': True,
            'matches': serializer.data
        })


