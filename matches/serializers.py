from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from django.utils import timezone
from .models import Match, Bet


class MatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'status', 'winner'
        ]


class MatchCreateSerializer(serializers.ModelSerializer):
    """Admin - Create match (no winner)"""
    class Meta:
        model = Match
        fields = [
            'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time'
        ]

    def validate(self, data):
        start_time = data.get('start_time')
        bet_close_time = data.get('bet_close_time')

        if not bet_close_time:
            raise ValidationError({"bet_close_time": ["Bet close time is required."]})

        if start_time and bet_close_time and bet_close_time >= start_time:
            raise ValidationError({
                "bet_close_time": ["Bet close time must be before start time."]
            })
        return data


class MatchUpdateSerializer(serializers.ModelSerializer):
    """Admin - Update match (includes winner)"""
    class Meta:
        model = Match
        fields = [
            'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'winner', 'status'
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

        if start_time and bet_close_time and bet_close_time >= start_time:
            raise ValidationError({
                "bet_close_time": ["Bet close time must be before start time."]
            })

        if winner and timezone.now() < instance.start_time:
            raise ValidationError({
                "winner": [
                    "Winner can only be appointed at or after the match start time."
                ]
            })

        return data


class PlaceBetSerializer(serializers.Serializer):
    match_id = serializers.IntegerField()
    chosen_option = serializers.ChoiceField(choices=['option_a', 'option_b'])
    stake = serializers.DecimalField(max_digits=12, decimal_places=2)


class SimpleMatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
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