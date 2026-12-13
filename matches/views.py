from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from .models import Match, Bet
from .serializers import (
    MatchSerializer, MatchCreateSerializer, MatchUpdateSerializer,
    PlaceBetSerializer, BetSerializer
)
from .permissions import IsAdminUser
from wallet.models import Transaction
from users.models import User


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50

    def get_paginated_response(self, data):
        return Response({
            'success': True,
            'message': 'Matches fetched successfully.',
            'count': self.page.paginator.count,
            'next': self.get_next_link(),
            'previous': self.get_previous_link(),
            'results': data
        })


class MatchListCreateView(APIView):
    """
    GET  /api/matches/          - List matches (role-based)
    POST /api/matches/          - Create match (Admin only)
    """
    pagination_class = StandardResultsSetPagination

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAdminUser()]
        return [IsAuthenticated()]

    @extend_schema(
        parameters=[
            OpenApiParameter(name='status', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=False,
                             description='Comma-separated statuses. Example: LIVE,UPCOMING'),
            OpenApiParameter(name='page', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False),
            OpenApiParameter(name='page_size', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False),
        ],
        responses={200: MatchSerializer(many=True)}
    )
    def get(self, request):
        user = request.user
        is_admin = getattr(user, 'role', None) == 'admin'

        matches = Match.objects.all().order_by('start_time')

        # Efficient status update (only non-final matches)
        for match in matches.exclude(status__in=['COMPLETED', 'CANCELLED']):
            match.update_status_based_on_time()

        # Re-fetch after possible updates
        matches = Match.objects.all().order_by('start_time')

        # Status filtering
        status_param = request.query_params.get('status')
        valid_statuses = {'UPCOMING', 'LIVE', 'BET_CLOSED', 'COMPLETED', 'CANCELLED'}

        if status_param:
            requested = [s.strip().upper() for s in status_param.split(',') if s.strip()]
            invalid = [s for s in requested if s not in valid_statuses]
            if invalid:
                raise ValidationError({"status": [f"Invalid status value(s): {', '.join(invalid)}"]})
        else:
            requested = None

        if is_admin:
            if requested:
                matches = matches.filter(status__in=requested)
        else:
            user_allowed = ['UPCOMING', 'LIVE']
            if requested:
                filtered = [s for s in requested if s in user_allowed]
                matches = matches.filter(status__in=filtered) if filtered else matches.none()
            else:
                matches = matches.filter(status__in=user_allowed)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(matches, request)
        serializer = MatchSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(request=MatchCreateSerializer, responses={201: MatchSerializer})
    def post(self, request):
        serializer = MatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        match = serializer.save(created_by=request.user)
        match.update_status_based_on_time()

        return Response({
            'success': True,
            'message': 'Match created successfully',
            'match': MatchSerializer(match).data
        }, status=status.HTTP_201_CREATED)


class MatchDetailView(APIView):
    """
    GET    /api/matches/<id>/     - Detail (Admin + User)
    PUT    /api/matches/<id>/     - Update (Admin only)
    PATCH  /api/matches/<id>/     - Partial update (Admin only)
    DELETE /api/matches/<id>/     - Delete (Admin only)
    """
    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsAuthenticated()]
        return [IsAdminUser()]

    def get_object(self, pk, user):
        try:
            match = Match.objects.get(pk=pk)
        except Match.DoesNotExist:
            raise ValidationError({"detail": ["Match not found"]})

        match.update_status_based_on_time()
        match.refresh_from_db()

        is_admin = getattr(user, 'role', None) == 'admin'
        if not is_admin and match.status not in ['UPCOMING', 'LIVE']:
            raise ValidationError({"detail": ["Match not found"]})

        return match

    @extend_schema(responses={200: MatchSerializer})
    def get(self, request, pk):
        match = self.get_object(pk, request.user)
        return Response({
            'success': True,
            'match': MatchSerializer(match).data
        })

    @extend_schema(request=MatchUpdateSerializer, responses={200: MatchSerializer})
    def put(self, request, pk):
        match = self.get_object(pk, request.user)
        serializer = MatchUpdateSerializer(match, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        match.refresh_from_db()
        match.update_status_based_on_time()
        match.refresh_from_db()
        return Response({
            'success': True,
            'message': 'Match updated successfully',
            'match': MatchSerializer(match).data
        })

    @extend_schema(request=MatchUpdateSerializer, responses={200: MatchSerializer})
    def patch(self, request, pk):
        match = self.get_object(pk, request.user)
        serializer = MatchUpdateSerializer(match, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        match.refresh_from_db()
        match.update_status_based_on_time()
        match.refresh_from_db()
        return Response({
            'success': True,
            'message': 'Match updated successfully',
            'match': MatchSerializer(match).data
        })

    def delete(self, request, pk):
        match = self.get_object(pk, request.user)
        match.delete()
        return Response({
            'success': True,
            'message': 'Match deleted successfully'
        })


class PlaceBetView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PlaceBetSerializer, responses={201: dict})
    def post(self, request):
        serializer = PlaceBetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        match_id = serializer.validated_data['match_id']
        chosen_option = serializer.validated_data['chosen_option']
        stake = serializer.validated_data['stake']

        if stake <= 0:
            raise ValidationError({"stake": ["Stake must be greater than 0"]})

        try:
            match = Match.objects.get(id=match_id)
        except Match.DoesNotExist:
            raise ValidationError({"match_id": ["Match not found"]})

        odds = match.odds_a if chosen_option == 'option_a' else match.odds_b
        potential_payout = stake * odds

        with transaction.atomic():
            match = Match.objects.select_for_update().get(id=match_id)
        
            match.update_status_based_on_time()
            match.refresh_from_db()

            if match.status != 'LIVE':
                raise ValidationError({"detail": ["Betting is closed for this match"]})

            if match.bet_close_time and timezone.now() >= match.bet_close_time:
                raise ValidationError({"detail": ["Betting time is over for this match"]})

            user = User.objects.select_for_update().get(id=request.user.id)

            if user.wallet_balance < stake:
                raise ValidationError({"detail": ["Insufficient wallet balance"]})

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
                direction='debit',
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
            OpenApiParameter(name='status', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=False)
        ],
        responses={200: BetSerializer(many=True)}
    )
    def get(self, request):
        status_filter = request.query_params.get('status')
        bets = Bet.objects.filter(user=request.user).select_related('match')

        if status_filter in ['pending', 'won', 'lost', 'cancelled', 'refunded']:
            bets = bets.filter(status=status_filter)

        serializer = BetSerializer(bets, many=True)
        return Response({
            'success': True,
            'bets': serializer.data
        })