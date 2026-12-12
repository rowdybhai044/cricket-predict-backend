from django.urls import path
from .views import TransactionHistoryView, AdminWalletAdjustmentView

urlpatterns = [
    path('transactions/', TransactionHistoryView.as_view(), name='transaction-history'),
    path('admin/adjust/', AdminWalletAdjustmentView.as_view(), name='admin-wallet-adjust'),
]