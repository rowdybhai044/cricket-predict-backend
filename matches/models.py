from django.db import models
from django.conf import settings
from decimal import Decimal


class Match(models.Model):
    STATUS_CHOICES = (
        ('upcoming', 'Upcoming'),
        ('live', 'Live'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    )

    GAME_TYPE_CHOICES = (
        ('T20', 'T20'),
        ('ODI', 'ODI'),
        ('Test', 'Test'),
        ('T10', 'T10'),
        ('Other', 'Other'),
    )

    title = models.CharField(max_length=255, help_text="e.g. India vs Australia")
    league_name = models.CharField(max_length=100, blank=True, help_text="e.g. IPL, World Cup, Asia Cup")
    game_type = models.CharField(max_length=20, choices=GAME_TYPE_CHOICES, default='T20')

    team_a = models.CharField(max_length=100)
    team_a_code = models.CharField(max_length=10, blank=True, help_text="e.g. RCB, CSK, MI, IND")
    team_b = models.CharField(max_length=100)
    team_b_code = models.CharField(max_length=10, blank=True, help_text="e.g. RCB, CSK, MI, AUS")

    option_a = models.CharField(max_length=100, help_text="Toss option A")
    option_b = models.CharField(max_length=100, help_text="Toss option B")

    odds_a = models.DecimalField(max_digits=5, decimal_places=2, default=1.90)
    odds_b = models.DecimalField(max_digits=5, decimal_places=2, default=1.90)

    start_time = models.DateTimeField()
    bet_close_time = models.DateTimeField(null=True, blank=True, help_text="Auto set to 5 mins before start_time")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='upcoming')

    winner = models.CharField(
        max_length=10,
        choices=(('option_a', 'Option A'), ('option_b', 'Option B')),
        null=True,
        blank=True
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_matches'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_time']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # Automatically set bet_close_time = 5 minutes before start_time
        if self.start_time:
            from datetime import timedelta
            self.bet_close_time = self.start_time - timedelta(minutes=5)
        super().save(*args, **kwargs)


class Bet(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('won', 'Won'),
        ('lost', 'Lost'),
        ('cancelled', 'Cancelled'),
        ('refunded', 'Refunded'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bets'
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='bets'
    )
    chosen_option = models.CharField(
        max_length=10,
        choices=(('option_a', 'Option A'), ('option_b', 'Option B'))
    )
    stake = models.DecimalField(max_digits=12, decimal_places=2)
    odds = models.DecimalField(max_digits=5, decimal_places=2)
    potential_payout = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.mobile} - {self.match.title}"

    def save(self, *args, **kwargs):
        if not self.potential_payout:
            self.potential_payout = self.stake * self.odds
        super().save(*args, **kwargs)