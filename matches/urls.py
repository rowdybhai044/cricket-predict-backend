from django.urls import path
from .views import (
    MatchListCreateView,
    MatchDetailView,
    PlaceBetView,
    MyBetsView,
    CancelMatchView,
    RefundMatchBetsView,
    MatchBetsView,
)

urlpatterns = [
    path('', MatchListCreateView.as_view(), name='match-list-create'),
    path('<int:pk>/', MatchDetailView.as_view(), name='match-detail'),

    # Match bets (Admin)
    path('<int:pk>/bets/', MatchBetsView.as_view(), name='match-bets'),

    # Cancellation & Refund
    path('<int:pk>/cancel/', CancelMatchView.as_view(), name='match-cancel'),
    path('<int:pk>/refund-bets/', RefundMatchBetsView.as_view(), name='match-refund-bets'),

    # Betting
    path('place-bet/', PlaceBetView.as_view(), name='place-bet'),
    path('my-bets/', MyBetsView.as_view(), name='my-bets'),
]