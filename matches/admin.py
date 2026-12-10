from django.contrib import admin
from django.utils import timezone
from django.db import transaction as db_transaction
from .models import Match, Bet
from wallet.models import Transaction


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'league_name', 'game_type',
        'team_a_code', 'team_b_code',
        'odds_a', 'odds_b', 'status', 'start_time', 'winner'
    )
    list_filter = ('status', 'game_type', 'league_name')
    search_fields = ('title', 'team_a', 'team_b', 'league_name', 'team_a_code', 'team_b_code')
    readonly_fields = ('created_at', 'updated_at')
    actions = ['set_status_live', 'set_status_completed']

    fieldsets = (
        ('Basic Info', {
            'fields': ('title', 'league_name', 'game_type', 'status')
        }),
        ('Teams', {
            'fields': (
                ('team_a', 'team_a_code'),
                ('team_b', 'team_b_code'),
            )
        }),
        ('Toss Options & Odds', {
            'fields': (
                ('option_a', 'odds_a'),
                ('option_b', 'odds_b'),
            )
        }),
        ('Timing', {
            'fields': ('start_time', 'bet_close_time')
        }),
        ('Result', {
            'fields': ('winner',),
            'description': 'Select winner to automatically settle all bets and mark as COMPLETED.'
        }),
        ('Meta', {
            'fields': ('created_by', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

        # Auto settle bets if winner is set
        if obj.winner and obj.status == 'COMPLETED':
            self.settle_bets(request, obj)

    def settle_bets(self, request, match):
        pending_bets = match.bets.filter(status='pending')
        settled_count = 0

        for bet in pending_bets:
            with db_transaction.atomic():
                user = bet.user

                if bet.chosen_option == match.winner:
                    payout = bet.potential_payout
                    user.wallet_balance += payout
                    user.save(update_fields=['wallet_balance'])

                    bet.status = 'won'
                    bet.settled_at = timezone.now()
                    bet.save(update_fields=['status', 'settled_at'])

                    Transaction.objects.create(
                        user=user,
                        type='bet_won',
                        amount=payout,
                        balance_after=user.wallet_balance,
                        reference=str(bet.id),
                        description=f"Won bet on {match.title}"
                    )
                else:
                    bet.status = 'lost'
                    bet.settled_at = timezone.now()
                    bet.save(update_fields=['status', 'settled_at'])

                    Transaction.objects.create(
                        user=user,
                        type='bet_lost',
                        amount=bet.stake,
                        balance_after=user.wallet_balance,
                        reference=str(bet.id),
                        description=f"Lost bet on {match.title}"
                    )
                settled_count += 1

        if settled_count > 0:
            self.message_user(request, f"Successfully settled {settled_count} bet(s) for match: {match.title}")

    @admin.action(description="Mark selected as Live")
    def set_status_live(self, request, queryset):
        queryset.update(status='live')

    @admin.action(description="Mark selected as Completed")
    def set_status_completed(self, request, queryset):
        queryset.update(status='completed')


@admin.register(Bet)
class BetAdmin(admin.ModelAdmin):
    list_display = ('user', 'match', 'chosen_option', 'stake', 'odds', 'potential_payout', 'status', 'created_at')
    list_filter = ('status', 'chosen_option')
    search_fields = ('user__mobile', 'match__title')
    readonly_fields = ('created_at', 'settled_at', 'potential_payout')