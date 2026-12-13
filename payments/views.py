from wallet.models import Transaction
from matches.admin import db_transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.exceptions import ValidationError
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


class ActiveQRView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: PaymentQRSerializer})
    def get(self, request):
        qr = PaymentQR.objects.filter(is_active=True).first()
        if not qr:
            raise ValidationError({"detail": ["No active QR code available"]})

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
        serializer.is_valid(raise_exception=True)

        amount = serializer.validated_data['amount']
        utr = serializer.validated_data['utr']
        screenshot = serializer.validated_data.get('screenshot')

        if amount < settings.MIN_DEPOSIT_AMOUNT:
            raise ValidationError({
                "amount": [f"Minimum deposit amount is ₹{settings.MIN_DEPOSIT_AMOUNT}"]
            })

        if DepositRequest.objects.filter(utr=utr).exists():
            raise ValidationError({"utr": ["This UTR has already been used"]})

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
        }, status=status.HTTP_201_CREATED)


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
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        amount = data['amount']
        method = data['method']
        user = request.user

        if amount < settings.MIN_WITHDRAWAL_AMOUNT:
            raise ValidationError({
                "amount": [f"Minimum withdrawal amount is ₹{settings.MIN_WITHDRAWAL_AMOUNT}"]
            })

        # Validate method fields
        if method == 'upi':
            if not data.get('upi_id'):
                raise ValidationError({"upi_id": ["UPI ID is required"]})
        else:  # bank
            required_fields = ['bank_name', 'account_number', 'ifsc_code', 'account_holder_name']
            for field in required_fields:
                if not data.get(field):
                    raise ValidationError({field: [f"{field.replace('_', ' ').title()} is required"]})

            # Confirm account number
            confirm_account = data.get('confirm_account_number')
            if not confirm_account:
                raise ValidationError({"confirm_account_number": ["Please confirm account number"]})
            if data.get('account_number') != confirm_account:
                raise ValidationError({"confirm_account_number": ["Account numbers do not match"]})

        # Check balance
        if user.wallet_balance < amount:
            raise ValidationError({"detail": ["Insufficient wallet balance"]})

        with db_transaction.atomic():
            # 1. Deduct wallet immediately
            user.wallet_balance -= amount
            user.save(update_fields=['wallet_balance'])

            # 2. Create withdrawal request
            withdrawal = WithdrawalRequest.objects.create(
                user=user,
                amount=amount,
                method=method,
                upi_id=data.get('upi_id', ''),
                bank_name=data.get('bank_name', ''),
                account_number=data.get('account_number', ''),
                ifsc_code=data.get('ifsc_code', ''),
                account_holder_name=data.get('account_holder_name', ''),
                status='pending'
            )

            # 3. Create Transaction
            Transaction.objects.create(
                user=user,
                type='withdrawal',
                direction='debit',
                amount=amount,
                balance_after=user.wallet_balance,
                reference=str(withdrawal.id),
                description=f"Withdrawal request of ₹{amount}"
            )

        return Response({
            'success': True,
            'message': 'Withdrawal request submitted successfully',
            'withdrawal': WithdrawalRequestSerializer(withdrawal).data,
            'new_balance': str(user.wallet_balance)
        }, status=status.HTTP_201_CREATED)


class MyWithdrawalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        withdrawals = WithdrawalRequest.objects.filter(user=request.user)
        serializer = WithdrawalRequestSerializer(withdrawals, many=True)
        return Response({
            'success': True,
            'withdrawals': serializer.data
        })