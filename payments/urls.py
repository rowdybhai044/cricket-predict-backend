from django.urls import path
from .views import (
    ActiveQRView,
    CreateDepositView,
    MyDepositsView,
    CreateWithdrawalView,
    MyWithdrawalsView
)

urlpatterns = [
    path('qr/', ActiveQRView.as_view(), name='active-qr'),
    path('deposit/', CreateDepositView.as_view(), name='create-deposit'),
    path('my-deposits/', MyDepositsView.as_view(), name='my-deposits'),
    path('withdraw/', CreateWithdrawalView.as_view(), name='create-withdraw'),
    path('my-withdrawals/', MyWithdrawalsView.as_view(), name='my-withdrawals'),
]