from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from django.conf import settings
from drf_spectacular.utils import extend_schema

from .models import DepositRequest, WithdrawalRequest, PaymentQR
from .serializers import (
    PaymentQRSerializer,
    DepositRequestSerializer,
    CreateDepositSerializer,
    WithdrawalRequestSerializer,
    CreateWithdrawalSerializer
)
from wallet.models import Transaction


class ActiveQRView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: PaymentQRSerializer})
    def get(self, request):
        qr = PaymentQR.objects.filter(is_active=True).first()
        if not qr:
            return Response({
                'success': False,
                'message': 'No active QR code available'
            }, status=404)

        serializer = PaymentQRSerializer(qr, context={'request': request})
        return Response({
            'success': True,
            'qr': serializer.data
        })


class CreateDepositView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=CreateDepositSerializer, responses={201: dict})
    def post(self, request):
        serializer = CreateDepositSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        amount = serializer.validated_data['amount']
        utr = serializer.validated_data['utr']
        screenshot = serializer.validated_data.get('screenshot')

        if amount < settings.MIN_DEPOSIT_AMOUNT:
            return Response({
                'success': False,
                'message': f'Minimum deposit amount is ₹{settings.MIN_DEPOSIT_AMOUNT}'
            }, status=400)

        # Check duplicate UTR
        if DepositRequest.objects.filter(utr=utr).exists():
            return Response({
                'success': False,
                'message': 'This UTR has already been used'
            }, status=400)

        deposit = DepositRequest.objects.create(
            user=request.user,
            amount=amount,
            utr=utr,
            screenshot=screenshot
        )

        return Response({
            'success': True,
            'message': 'Deposit request submitted successfully. Waiting for admin approval.',
            'deposit': DepositRequestSerializer(deposit).data
        }, status=201)


class MyDepositsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        deposits = DepositRequest.objects.filter(user=request.user)
        serializer = DepositRequestSerializer(deposits, many=True)
        return Response({
            'success': True,
            'deposits': serializer.data
        })


class CreateWithdrawalView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=CreateWithdrawalSerializer, responses={201: dict})
    def post(self, request):
        serializer = CreateWithdrawalSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        data = serializer.validated_data
        amount = data['amount']
        method = data['method']
        user = request.user

        if amount < settings.MIN_WITHDRAWAL_AMOUNT:
            return Response({
                'success': False,
                'message': f'Minimum withdrawal amount is ₹{settings.MIN_WITHDRAWAL_AMOUNT}'
            }, status=400)

        if user.wallet_balance < amount:
            return Response({
                'success': False,
                'message': 'Insufficient wallet balance'
            }, status=400)

        # Only one pending withdrawal allowed
        if WithdrawalRequest.objects.filter(user=user, status='pending').exists():
            return Response({
                'success': False,
                'message': 'You already have a pending withdrawal request'
            }, status=400)

        # Validate method fields
        if method == 'upi':
            if not data.get('upi_id'):
                return Response({'success': False, 'message': 'UPI ID is required'}, status=400)
        else:  # bank
            required = ['bank_name', 'account_number', 'ifsc_code', 'account_holder_name']
            for field in required:
                if not data.get(field):
                    return Response({'success': False, 'message': f'{field} is required'}, status=400)

        withdrawal = WithdrawalRequest.objects.create(
            user=user,
            amount=amount,
            method=method,
            upi_id=data.get('upi_id', ''),
            bank_name=data.get('bank_name', ''),
            account_number=data.get('account_number', ''),
            ifsc_code=data.get('ifsc_code', ''),
            account_holder_name=data.get('account_holder_name', '')
        )

        return Response({
            'success': True,
            'message': 'Withdrawal request submitted successfully',
            'withdrawal': WithdrawalRequestSerializer(withdrawal).data
        }, status=201)


class MyWithdrawalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        withdrawals = WithdrawalRequest.objects.filter(user=request.user)
        serializer = WithdrawalRequestSerializer(withdrawals, many=True)
        return Response({
            'success': True,
            'withdrawals': serializer.data
        })