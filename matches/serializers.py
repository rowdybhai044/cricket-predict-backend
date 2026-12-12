from rest_framework import serializers
from rest_framework.exceptions import ValidationError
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


class PlaceBetSerializer(serializers.Serializer):
    match_id = serializers.IntegerField()
    chosen_option = serializers.ChoiceField(choices=['option_a', 'option_b'])
    stake = serializers.DecimalField(max_digits=12, decimal_places=2)


class SimpleMatchSerializer(serializers.ModelSerializer):
    """Lightweight match details for My Bets"""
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
            'id',
            'match',                 # ← Full match object
            'chosen_option',
            'stake',
            'odds',
            'potential_payout',
            'status',
            'created_at',
            'settled_at'
        ]


class AdminMatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Match
        fields = [
            'id', 'title', 'league_name', 'game_type',
            'team_a', 'team_a_code', 'team_b', 'team_b_code',
            'option_a', 'option_b', 'odds_a', 'odds_b',
            'start_time', 'bet_close_time', 'status', 'winner'
        ]
        read_only_fields = ['id', 'status']


class AdminCreateMatchSerializer(serializers.ModelSerializer):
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

        if start_time and bet_close_time:
            if bet_close_time >= start_time:
                raise ValidationError({
                    "bet_close_time": ["Bet close time must be before start time."]
                })

        return data