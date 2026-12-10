from django.urls import path
from .views import (
    MatchListView,
    PlaceBetView,
    MyBetsView,
    AdminMatchListCreateView,
    AdminMatchDetailView,
    AdminMatchListView,
    UserLiveMatchesView,
)

urlpatterns = [
    # ========== USER APIs ==========
    path('', MatchListView.as_view(), name='match-list'),                    # LIVE + BET_CLOSED
    path('live/', UserLiveMatchesView.as_view(), name='user-live-matches'),  # Only LIVE
    path('place-bet/', PlaceBetView.as_view(), name='place-bet'),
    path('my-bets/', MyBetsView.as_view(), name='my-bets'),

    # ========== ADMIN APIs ==========
    path('admin/', AdminMatchListCreateView.as_view(), name='admin-match-list-create'),
    path('admin/list/', AdminMatchListView.as_view(), name='admin-match-list'),  # with status filter
    path('admin/<int:pk>/', AdminMatchDetailView.as_view(), name='admin-match-detail'),
]