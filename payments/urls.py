from django.urls import path
from .views import (
    ActiveQRView,
    CreateDepositView,
    MyDepositsView,
    CreateWithdrawalView,
    MyWithdrawalsView,

    AdminDepositListView,
    AdminDepositApproveView,
    AdminDepositRejectView,
    AdminWithdrawalListView,
    AdminWithdrawalPayView,
    AdminWithdrawalRejectView,

    AdminQRListView,
    AdminQRCreateView, 
    AdminQRActivateView,
    AdminQRDeleteView,
)

urlpatterns = [
    # User
    path('qr/', ActiveQRView.as_view(), name='active-qr'),
    path('deposit/', CreateDepositView.as_view(), name='create-deposit'),
    path('my-deposits/', MyDepositsView.as_view(), name='my-deposits'),
    path('withdraw/', CreateWithdrawalView.as_view(), name='create-withdrawal'),
    path('my-withdrawals/', MyWithdrawalsView.as_view(), name='my-withdrawals'),

    # Admin
    path('deposits/', AdminDepositListView.as_view(), name='admin-deposits'),
    path('deposits/<int:pk>/approve/', AdminDepositApproveView.as_view(), name='admin-deposit-approve'),
    path('deposits/<int:pk>/reject/', AdminDepositRejectView.as_view(), name='admin-deposit-reject'),
    path('withdrawals/', AdminWithdrawalListView.as_view(), name='admin-withdrawals'),
    path('withdrawals/<int:pk>/pay/', AdminWithdrawalPayView.as_view(), name='admin-withdrawal-pay'),
    path('withdrawals/<int:pk>/reject/', AdminWithdrawalRejectView.as_view(), name='admin-withdrawal-reject'),

    #QR
    path('qr/admin/', AdminQRListView.as_view(), name='admin-qr-list'),
    path('qr/admin/create/', AdminQRCreateView.as_view(), name='admin-qr-create'),
    path('qr/admin/<int:pk>/activate/', AdminQRActivateView.as_view(), name='admin-qr-activate'),
    path('qr/admin/<int:pk>/delete/', AdminQRDeleteView.as_view(), name='admin-qr-delete'),
]