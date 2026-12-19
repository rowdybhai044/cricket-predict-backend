from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from django.utils import timezone
from .models import Match, Bet, Team
from django.db.models import Count, Sum, Q
from decimal import Decimal


class MatchTeamSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = Team
        fields = ['id', 'name', 'short_name', 'league', 'image']

    def get_image(self, obj):
        request = self.context.get('request')

        if obj.image:
            url = obj.image.url
            return request.build_absolute_uri(url) if request else url

        return None


class MatchSerializer(serializers.ModelSerializer):
    team_a_ref = serializers.PrimaryKeyRelatedField(read_only=True)
    team_b_ref = serializers.PrimaryKeyRelatedField(read_only=True)

    team_a_details = MatchTeamSerializer(source='team_a_ref', read_only=True)
    team_b_details = MatchTeamSerializer(source='team_b_ref', read_only=True)

    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'team_a_ref', 'team_a_details',
            'team_b_ref', 'team_b_details',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'status', 'winner'
        ]


class MatchCreateSerializer(serializers.ModelSerializer):
    """Admin - Create match using Team references only."""

    team_a_ref = serializers.PrimaryKeyRelatedField(
        queryset=Team.objects.filter(is_active=True),
        required=True
    )
    team_b_ref = serializers.PrimaryKeyRelatedField(
        queryset=Team.objects.filter(is_active=True),
        required=True
    )

    class Meta:
        model = Match
        fields = [
            'title', 'league_name', 'game_type',
            'team_a_ref', 'team_b_ref',
            'odds_a', 'odds_b',
            'start_time', 'bet_close_time'
        ]

    def validate(self, data):
        start_time = data.get('start_time')
        bet_close_time = data.get('bet_close_time')

        if not bet_close_time:
            raise ValidationError({
                'bet_close_time': ['Bet close time is required.']
            })

        if start_time and bet_close_time >= start_time:
            raise ValidationError({
                'bet_close_time': [
                    'Bet close time must be before start time.'
                ]
            })

        team_a = data['team_a_ref']
        team_b = data['team_b_ref']

        # Automatically generate team information and betting options.
        data['team_a'] = team_a.name
        data['team_a_code'] = team_a.short_name
        data['team_b'] = team_b.name
        data['team_b_code'] = team_b.short_name

        data['option_a'] = team_a.short_name
        data['option_b'] = team_b.short_name

        return data


class MatchUpdateSerializer(serializers.ModelSerializer):
    """Admin - Update match using Team references only."""

    team_a_ref = serializers.PrimaryKeyRelatedField(
        queryset=Team.objects.filter(is_active=True),
        required=False
    )
    team_b_ref = serializers.PrimaryKeyRelatedField(
        queryset=Team.objects.filter(is_active=True),
        required=False
    )

    class Meta:
        model = Match
        fields = [
            'title', 'league_name', 'game_type',
            'team_a_ref', 'team_b_ref',
            'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'winner'
        ]

    def validate(self, data):
        instance = self.instance

        start_time = data.get(
            'start_time',
            instance.start_time if instance else None
        )
        bet_close_time = data.get(
            'bet_close_time',
            instance.bet_close_time if instance else None
        )
        winner = data.get('winner')

        if instance and instance.winner:
            if winner is not None and winner != instance.winner:
                raise ValidationError({
                    'winner': [
                        'Winner has already been assigned and cannot be changed.'
                    ]
                })

        if start_time and bet_close_time and bet_close_time >= start_time:
            raise ValidationError({
                'bet_close_time': [
                    'Bet close time must be before start time.'
                ]
            })

        if winner and instance and timezone.now() < instance.start_time:
            raise ValidationError({
                'winner': [
                    'Winner can only be appointed at or after the match start time.'
                ]
            })

        # Update Team A information only when Team A is supplied.
        if 'team_a_ref' in data:
            team_a = data['team_a_ref']

            data['team_a'] = team_a.name
            data['team_a_code'] = team_a.short_name
            data['option_a'] = team_a.short_name

        # Update Team B information only when Team B is supplied.
        if 'team_b_ref' in data:
            team_b = data['team_b_ref']

            data['team_b'] = team_b.name
            data['team_b_code'] = team_b.short_name
            data['option_b'] = team_b.short_name

        return data


class PlaceBetSerializer(serializers.Serializer):
    match_id = serializers.IntegerField()
    chosen_option = serializers.ChoiceField(choices=['option_a', 'option_b'])
    stake = serializers.DecimalField(max_digits=12, decimal_places=2)


class SimpleMatchSerializer(serializers.ModelSerializer):
    team_a_ref = serializers.PrimaryKeyRelatedField(read_only=True)
    team_b_ref = serializers.PrimaryKeyRelatedField(read_only=True)

    team_a_details = MatchTeamSerializer(source='team_a_ref', read_only=True)
    team_b_details = MatchTeamSerializer(source='team_b_ref', read_only=True)

    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'team_a_ref', 'team_a_details',
            'team_b_ref', 'team_b_details',
            'option_a', 'option_b',
            'start_time', 'bet_close_time', 'status', 'winner'
        ]


class BetSerializer(serializers.ModelSerializer):
    match = SimpleMatchSerializer(read_only=True)

    class Meta:
        model = Bet
        fields = [
            'id', 'match', 'chosen_option', 'stake', 'odds',
            'potential_payout', 'status', 'created_at', 'settled_at'
        ]


class MatchBetStatisticsSerializer(serializers.Serializer):
    total_bets = serializers.IntegerField()
    total_stake = serializers.DecimalField(max_digits=14, decimal_places=2)
    pending = serializers.IntegerField()
    won = serializers.IntegerField()
    lost = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    refunded = serializers.IntegerField()


class MatchDetailSerializer(serializers.ModelSerializer):
    bet_statistics = serializers.SerializerMethodField()

    team_a_ref = serializers.PrimaryKeyRelatedField(read_only=True)
    team_b_ref = serializers.PrimaryKeyRelatedField(read_only=True)

    team_a_details = MatchTeamSerializer(source='team_a_ref', read_only=True)
    team_b_details = MatchTeamSerializer(source='team_b_ref', read_only=True)

    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'team_a_ref', 'team_a_details',
            'team_b_ref', 'team_b_details',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'status', 'winner',
            'bet_statistics'
        ]

    def get_bet_statistics(self, obj):
        stats = obj.bets.aggregate(
            total_bets=Count('id'),
            total_stake=Sum('stake'),
            pending=Count('id', filter=Q(status='pending')),
            won=Count('id', filter=Q(status='won')),
            lost=Count('id', filter=Q(status='lost')),
            cancelled=Count('id', filter=Q(status='cancelled')),
            refunded=Count('id', filter=Q(status='refunded')),
        )
        return {
            "total_bets": stats['total_bets'] or 0,
            "total_stake": str(stats['total_stake'] or Decimal('0.00')),
            "pending": stats['pending'] or 0,
            "won": stats['won'] or 0,
            "lost": stats['lost'] or 0,
            "cancelled": stats['cancelled'] or 0,
            "refunded": stats['refunded'] or 0,
        }


class MatchBetUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    mobile = serializers.SerializerMethodField()

    def get_mobile(self, obj):
        mobile = obj.mobile or ""
        if len(mobile) >= 4:
            return mobile[:4] + "****" + mobile[-2:]
        return "****"


class MatchBetSerializer(serializers.ModelSerializer):
    user = MatchBetUserSerializer(read_only=True)

    class Meta:
        model = Bet
        fields = [
            'id', 'user', 'chosen_option', 'stake', 'odds',
            'potential_payout', 'status', 'created_at'
        ]


class TeamSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = Team
        fields = [
            'id',
            'name',
            'short_name',
            'league',
            'image',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_image(self, obj):
        request = self.context.get('request')

        if obj.image:
            url = obj.image.url
            return request.build_absolute_uri(url) if request else url

        return None


class TeamCreateUpdateSerializer(serializers.ModelSerializer):

    class Meta:
        model = Team
        fields = [
            'name',
            'short_name',
            'league',
            'image',
            'is_active',
        ]

    def validate_name(self, value):
        value = (value or '').strip()

        if not value:
            raise ValidationError("Team name is required.")

        return value

    def validate_short_name(self, value):
        value = (value or '').strip().upper()

        if not value:
            raise ValidationError("Team short name is required.")

        return value

    def validate(self, attrs):
        instance = self.instance

        league = attrs.get(
            'league',
            instance.league if instance else None
        )
        short_name = attrs.get(
            'short_name',
            instance.short_name if instance else None
        )

        if league and short_name:
            queryset = Team.objects.filter(
                league=league,
                short_name__iexact=short_name
            )

            if instance:
                queryset = queryset.exclude(pk=instance.pk)

            if queryset.exists():
                raise ValidationError({
                    'short_name': [
                        'This short name already exists in this league.'
                    ]
                })

        return attrs

