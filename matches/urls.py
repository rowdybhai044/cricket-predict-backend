from django.urls import path
from .views import (
    MatchListView,
    PlaceBetView,
    MyBetsView,
    AdminMatchListCreateView,
    AdminMatchDetailView,
)

urlpatterns = [
    # User APIs
    path('', MatchListView.as_view(), name='match-list'),
    path('place-bet/', PlaceBetView.as_view(), name='place-bet'),
    path('my-bets/', MyBetsView.as_view(), name='my-bets'),

    # Admin APIs
    path('admin/', AdminMatchListCreateView.as_view(), name='admin-match-list-create'),
    path('admin/<int:pk>/', AdminMatchDetailView.as_view(), name='admin-match-detail'),
]