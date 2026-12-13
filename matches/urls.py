from django.urls import path
from .views import (
    MatchListCreateView,
    MatchDetailView,
    PlaceBetView,
    MyBetsView,
)

urlpatterns = [
    # List + Create
    path('', MatchListCreateView.as_view(), name='match-list-create'),

    # Detail + Update + Delete
    path('<int:pk>/', MatchDetailView.as_view(), name='match-detail'),

    # Betting
    path('place-bet/', PlaceBetView.as_view(), name='place-bet'),
    path('my-bets/', MyBetsView.as_view(), name='my-bets'),
]