from django.urls import path
from .views import MatchListView, PlaceBetView, MyBetsView

urlpatterns = [
    path('', MatchListView.as_view(), name='match-list'),
    path('place-bet/', PlaceBetView.as_view(), name='place-bet'),
    path('my-bets/', MyBetsView.as_view(), name='my-bets'),
]