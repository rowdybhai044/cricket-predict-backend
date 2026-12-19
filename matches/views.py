from .permissions import IsAdminUser, IsSuperUser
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
from django.db.models import Q
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.exceptions import NotFound

from .models import Match, Bet, Team
from .serializers import (
    MatchSerializer, MatchCreateSerializer, MatchUpdateSerializer,
    PlaceBetSerializer, BetSerializer,
    MatchDetailSerializer, MatchBetSerializer,
    TeamSerializer, TeamCreateUpdateSerializer,
)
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


class TeamPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50

    def get_paginated_response(self, data):
        return Response({
            'success': True,
            'message': 'Teams fetched successfully.',
            'count': self.page.paginator.count,
            'next': self.get_next_link(),
            'previous': self.get_previous_link(),
            'results': data,
        })


class MyBetsPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50

    def get_paginated_response(self, data):
        return Response({
            'success': True,
            'message': 'Bets fetched successfully.',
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

        matches = Match.objects.select_related(
            'team_a_ref',
            'team_b_ref'
        ).order_by('start_time')

        # Efficient status update (only non-final matches)
        for match in matches.exclude(status__in=['COMPLETED', 'CANCELLED']):
            match.update_status_based_on_time()

        # Re-fetch after possible updates
        matches = Match.objects.select_related(
            'team_a_ref',
            'team_b_ref'
        ).order_by('start_time')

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
        serializer = MatchSerializer(
            page,
            many=True,
            context={'request': request}
        )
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
            'match': MatchSerializer(
                match,
                context={'request': request}
            ).data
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

            match.update_status_based_on_time()

            match = Match.objects.select_related(
                'team_a_ref',
                'team_b_ref'
            ).get(pk=pk)
        except Match.DoesNotExist:
            raise ValidationError({"detail": ["Match not found"]})

        is_admin = getattr(user, 'role', None) == 'admin'
        if not is_admin and match.status not in ['UPCOMING', 'LIVE']:
            raise ValidationError({"detail": ["Match not found"]})

        return match

    @extend_schema(responses={200: MatchDetailSerializer})
    def get(self, request, pk):
        match = self.get_object(pk, request.user)

        is_admin = getattr(request.user, 'role', None) == 'admin'

        serializer_class = MatchDetailSerializer if is_admin else MatchSerializer
        serializer = serializer_class(
            match,
            context={'request': request}
        )

        return Response({
            'success': True,
            'data': serializer.data
        })

    def update_match(self, request, pk, partial=False):
        with transaction.atomic():
            try:
                match = Match.objects.select_for_update().select_related(
                    'team_a_ref',
                    'team_b_ref'
                ).get(pk=pk)
            except Match.DoesNotExist:
                raise ValidationError({"detail": ["Match not found"]})

            previous_winner = match.winner
            
            serializer = MatchUpdateSerializer(
                match,
                data=request.data,
                partial=partial
            )
            serializer.is_valid(raise_exception=True)

            serializer.save()

            settled_count = 0

            # Settle bets only when a winner is assigned for the first time.
            if previous_winner is None and match.winner is not None:
                settled_count = self.settle_match_bets(match)

            match = Match.objects.select_related(
                'team_a_ref',
                'team_b_ref'
            ).get(pk=pk)

        return Response({
            'success': True,
            'message': 'Match updated successfully',
            'settled_bets': settled_count,
            'match': MatchSerializer(
                match,
                context={'request': request}
            ).data
        })


    def put(self, request, pk):
        return self.update_match(request, pk, partial=False)


    def patch(self, request, pk):
        return self.update_match(request, pk, partial=True)

    def delete(self, request, pk):
        match = self.get_object(pk, request.user)
        match.delete()
        return Response({
            'success': True,
            'message': 'Match deleted successfully'
        })

    
    def settle_match_bets(self, match):
        """
        Settle all pending bets after an admin assigns the winner.
        Must be called inside transaction.atomic().
        """
        pending_bets = list(
            match.bets.select_for_update()
            .filter(status='pending')
            .order_by('user_id', 'id')
        )

        settled_count = 0

        for bet in pending_bets:
            user = User.objects.select_for_update().get(id=bet.user_id)

            if bet.chosen_option == match.winner:
                # Winning bet: credit the full potential payout.
                user.wallet_balance += bet.potential_payout
                user.save(update_fields=['wallet_balance'])

                bet.status = 'won'

                Transaction.objects.create(
                    user=user,
                    type='bet_won',
                    direction='credit',
                    amount=bet.potential_payout,
                    balance_after=user.wallet_balance,
                    reference=str(bet.id),
                    description=f"Bet won on {match.title}"
                )
            else:
                # Losing bet: stake was already deducted when placed.
                bet.status = 'lost'

            bet.settled_at = timezone.now()
            bet.save(update_fields=['status', 'settled_at'])

            settled_count += 1

        return settled_count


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

        with transaction.atomic():
            # Lock match first (coordinates with cancel/refund)
            try:
                match = Match.objects.select_for_update().get(id=match_id)
            except Match.DoesNotExist:
                raise ValidationError({"match_id": ["Match not found"]})

            match.update_status_based_on_time()
            match.refresh_from_db()

            if match.status != 'LIVE':
                raise ValidationError({"detail": ["Betting is closed for this match"]})

            if match.bet_close_time and timezone.now() >= match.bet_close_time:
                raise ValidationError({"detail": ["Betting time is over for this match"]})

            # Lock user wallet
            user = User.objects.select_for_update().get(id=request.user.id)

            if user.wallet_balance < stake:
                raise ValidationError({"detail": ["Insufficient wallet balance"]})

            odds = match.odds_a if chosen_option == 'option_a' else match.odds_b
            potential_payout = stake * odds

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
            'bet': BetSerializer(
                bet,
                context={'request': request}
            ).data,
            'new_balance': str(user.wallet_balance)
        }, status=status.HTTP_201_CREATED)


class MyBetsView(APIView):
    permission_classes = [IsAuthenticated]
    pagination_class = MyBetsPagination

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name='status',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Filter by pending, won, lost, cancelled or refunded.'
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
        ],
        responses={200: BetSerializer(many=True)}
    )
    def get(self, request):
        status_filter = request.query_params.get('status')

        bets = Bet.objects.filter(
            user=request.user
        ).select_related(
            'match',
            'match__team_a_ref',
            'match__team_b_ref'
        ).order_by('-created_at', '-id')

        if status_filter:
            valid_statuses = [
                'pending', 'won', 'lost', 'cancelled', 'refunded'
            ]

            if status_filter not in valid_statuses:
                raise ValidationError({
                    'status': ['Invalid bet status.']
                })

            bets = bets.filter(status=status_filter)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(bets, request)

        serializer = BetSerializer(
            page,
            many=True,
            context={'request': request}
        )

        return paginator.get_paginated_response(serializer.data)
        

class CancelMatchView(APIView):
    """
    POST /api/matches/<id>/cancel/
    Admin only
    """
    permission_classes = [IsAdminUser]

    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        with transaction.atomic():
            try:
                match = Match.objects.select_for_update().get(pk=pk)
            except Match.DoesNotExist:
                raise ValidationError({"detail": ["Match not found"]})

            # Status check (never overwrite terminal statuses)
            if match.status == 'CANCELLED':
                raise ValidationError({"detail": ["Match is already cancelled."]})

            if match.status == 'COMPLETED':
                raise ValidationError({"detail": ["Completed matches cannot be cancelled."]})

            if match.status not in ['UPCOMING', 'LIVE', 'BET_CLOSED']:
                # Refresh time-based status first
                match.update_status_based_on_time()
                match.refresh_from_db()

                if match.status not in ['UPCOMING', 'LIVE', 'BET_CLOSED']:
                    raise ValidationError({
                        "detail": [f"Match with status {match.status} cannot be cancelled."]
                    })

            # Check pending bets
            pending_count = match.bets.filter(status='pending').count()
            if pending_count > 0:
                raise ValidationError({
                    "detail": [
                        f"You need to settle the bets for this match before cancelling. "
                        f"There are {pending_count} pending bet(s)."
                    ]
                })

            # Safe to cancel
            match.status = 'CANCELLED'
            match.save(update_fields=['status', 'updated_at'])

        return Response({
            "success": True,
            "message": "Match cancelled successfully.",
            'match': MatchSerializer(
                match,
                context={'request': request}
            ).data
        })


class RefundMatchBetsView(APIView):
    """
    POST /api/matches/<id>/refund-bets/
    Admin only - Refund all pending bets of a match
    """
    permission_classes = [IsAdminUser]

    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        with transaction.atomic():
            try:
                match = Match.objects.select_for_update().get(pk=pk)
            except Match.DoesNotExist:
                raise ValidationError({"detail": ["Match not found"]})

            if match.status == 'CANCELLED':
                raise ValidationError({"detail": ["Match is already cancelled."]})

            if match.status == 'COMPLETED':
                raise ValidationError({"detail": ["Cannot refund bets of a completed match."]})

            # Lock all pending bets
            pending_bets = list(
                match.bets.select_for_update().filter(status='pending')
            )

            if not pending_bets:
                return Response({
                    "success": True,
                    "message": "No pending bets to refund.",
                    "refunded_count": 0
                })

            refunded_count = 0

            for bet in pending_bets:
                # Lock user row
                user = User.objects.select_for_update().get(id=bet.user_id)

                # Credit original stake
                user.wallet_balance += bet.stake
                user.save(update_fields=['wallet_balance'])

                # Update bet
                bet.status = 'refunded'
                bet.settled_at = timezone.now()
                bet.save(update_fields=['status', 'settled_at'])

                # Create refund transaction
                Transaction.objects.create(
                    user=user,
                    type='bet_refund',
                    direction='credit',
                    amount=bet.stake,
                    balance_after=user.wallet_balance,
                    reference=str(bet.id),
                    description=f"Bet refunded on {match.title}"
                )
                refunded_count += 1

        return Response({
            "success": True,
            "message": f"Successfully refunded {refunded_count} bet(s).",
            "refunded_count": refunded_count
        })


class MatchBetsView(APIView):
    """
    GET /api/matches/<id>/bets/
    Admin only - Paginated list of bets for a specific match
    """
    permission_classes = [IsAdminUser]
    pagination_class = StandardResultsSetPagination

    @extend_schema(
        parameters=[
            OpenApiParameter(name='page', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False),
            OpenApiParameter(name='page_size', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=False),
        ],
        responses={200: MatchBetSerializer(many=True)}
    )
    def get(self, request, pk):
        try:
            match = Match.objects.get(pk=pk)
        except Match.DoesNotExist:
            raise ValidationError({"detail": ["Match not found"]})

        bets = Bet.objects.filter(match=match).select_related('user').order_by('-created_at')

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(bets, request)
        serializer = MatchBetSerializer(page, many=True)

        return Response({
            "success": True,
            "data": {
                "count": paginator.page.paginator.count,
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
                "results": serializer.data
            }
        })


class TeamListCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        return [IsAdminUser()]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name='search',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Search by team name or short name.'
            ),
            OpenApiParameter(
                name='league',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Filter by league.'
            ),
            OpenApiParameter(
                name='is_active',
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Filter active or inactive teams.'
            ),
            OpenApiParameter(
                name='page',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
            OpenApiParameter(
                name='page_size',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={200: TeamSerializer(many=True)}
    )
    def get(self, request):
        teams = Team.objects.all()

        # By default, show active teams only.
        active_param = request.query_params.get('is_active')

        if active_param is None:
            teams = teams.filter(is_active=True)
        elif active_param.lower() in ['true', '1']:
            teams = teams.filter(is_active=True)
        elif active_param.lower() in ['false', '0']:
            teams = teams.filter(is_active=False)
        else:
            raise ValidationError({
                'is_active': ['Enter true or false.']
            })

        # League filter
        league = request.query_params.get('league')

        if league:
            valid_leagues = dict(Team.LEAGUE_CHOICES)

            if league not in valid_leagues:
                raise ValidationError({
                    'league': ['Invalid league.']
                })

            teams = teams.filter(league=league)

        # Search
        search = request.query_params.get('search', '').strip()

        if search:
            teams = teams.filter(
                Q(name__icontains=search) |
                Q(short_name__icontains=search)
            )

        teams = teams.order_by('league', 'name')

        paginator = TeamPagination()
        page = paginator.paginate_queryset(teams, request)

        serializer = TeamSerializer(
            page,
            many=True,
            context={'request': request}
        )

        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        request=TeamCreateUpdateSerializer,
        responses={201: TeamSerializer}
    )
    def post(self, request):
        serializer = TeamCreateUpdateSerializer(
            data=request.data,
            context={'request': request}
        )

        serializer.is_valid(raise_exception=True)
        team = serializer.save()

        return Response({
            'success': True,
            'message': 'Team created successfully.',
            'data': TeamSerializer(
                team,
                context={'request': request}
            ).data
        }, status=status.HTTP_201_CREATED)


class TeamDetailView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        return [IsAdminUser()]

    def get_object(self, pk):
        try:
            return Team.objects.get(pk=pk)
        except Team.DoesNotExist:
            raise NotFound("Team not found.")

    @extend_schema(
        responses={200: TeamSerializer}
    )
    def get(self, request, pk):
        team = self.get_object(pk)

        serializer = TeamSerializer(
            team,
            context={'request': request}
        )

        return Response({
            'success': True,
            'data': serializer.data
        })

    @extend_schema(
        request=TeamCreateUpdateSerializer,
        responses={200: TeamSerializer}
    )
    def patch(self, request, pk):
        team = self.get_object(pk)

        serializer = TeamCreateUpdateSerializer(
            team,
            data=request.data,
            partial=True,
            context={'request': request}
        )

        serializer.is_valid(raise_exception=True)
        team = serializer.save()

        return Response({
            'success': True,
            'message': 'Team updated successfully.',
            'data': TeamSerializer(
                team,
                context={'request': request}
            ).data
        })

        