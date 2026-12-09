from django.db import models
from django.conf import settings
from decimal import Decimal


class Match(models.Model):
    STATUS_CHOICES = (
        ('LIVE', 'Live'),
        ('BET_CLOSED', 'Bet Closed'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    )

    GAME_TYPE_CHOICES = (
        ('T20', 'T20'),
        ('ODI', 'ODI'),
        ('Test', 'Test'),
        ('T10', 'T10'),
        ('Other', 'Other'),
    )

    title = models.CharField(max_length=255, help_text="e.g. India vs Australia")
    league_name = models.CharField(max_length=100, blank=True, help_text="e.g. IPL, World Cup")
    game_type = models.CharField(max_length=20, choices=GAME_TYPE_CHOICES, default='T20')

    team_a = models.CharField(max_length=100)
    team_a_code = models.CharField(max_length=10, blank=True, help_text="e.g. IND, RCB")
    team_b = models.CharField(max_length=100)
    team_b_code = models.CharField(max_length=10, blank=True, help_text="e.g. AUS, CSK")

    option_a = models.CharField(max_length=100, help_text="Toss option A")
    option_b = models.CharField(max_length=100, help_text="Toss option B")

    odds_a = models.DecimalField(max_digits=5, decimal_places=2, default=1.90)
    odds_b = models.DecimalField(max_digits=5, decimal_places=2, default=1.90)

    start_time = models.DateTimeField()
    bet_close_time = models.DateTimeField(null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='LIVE')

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
        # If winner is set → force COMPLETED
        if self.winner:
            self.status = 'COMPLETED'

        super().save(*args, **kwargs)

    def update_status_based_on_time(self):
        """
        Automatically update status based on current time.
        Call this before returning match data.
        """
        from django.utils import timezone
        now = timezone.now()

        # Don't change if already Completed or Cancelled
        if self.status in ['COMPLETED', 'CANCELLED']:
            return False

        if self.bet_close_time and now >= self.bet_close_time:
            if self.status != 'BET_CLOSED':
                self.status = 'BET_CLOSED'
                self.save(update_fields=['status', 'updated_at'])
                return True
        else:
            if self.status != 'LIVE':
                self.status = 'LIVE'
                self.save(update_fields=['status', 'updated_at'])
                return True

        return False
        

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