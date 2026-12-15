from django.db import transaction as db_transaction
from django.db.models import Q
from django.db import models 
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import IntegrityError

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.pagination import PageNumberPagination

from drf_spectacular.utils import extend_schema

from matches.permissions import IsAdminUser
from wallet.models import Transaction

from .models import DepositRequest, WithdrawalRequest, PaymentQR
from .serializers import (
    PaymentQRSerializer,
    DepositRequestSerializer,
    CreateDepositSerializer,
    WithdrawalRequestSerializer,
    CreateWithdrawalSerializer, 
    AdminDepositSerializer, 
    AdminWithdrawalSerializer, 
    AdminNoteSerializer,
    AdminPaymentQRSerializer,
    AdminPaymentQRCreateSerializer
)


User = get_user_model()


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

        try:
            deposit = DepositRequest.objects.create(
                user=request.user,
                amount=amount,
                utr=utr,
                screenshot=screenshot
            )
        except IntegrityError:
            raise ValidationError({
                "utr": ["This UTR has already been used"]
            })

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

        with db_transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)

            if user.wallet_balance < amount:
                raise ValidationError({"detail": ["Insufficient wallet balance"]})

            user.wallet_balance -= amount
            user.save(update_fields=['wallet_balance'])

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


class StandardPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50


class AdminDepositListView(APIView):
    permission_classes = [IsAdminUser]
    pagination_class = StandardPagination

    def get(self, request):
        status_filter = request.query_params.get('status')
        search = request.query_params.get('search')

        qs = DepositRequest.objects.select_related('user', 'processed_by').all()

        # Status filtering
        if status_filter == 'history':
            qs = qs.filter(status__in=['approved', 'rejected'])

        elif status_filter in ['pending', 'approved', 'rejected']:
            qs = qs.filter(status=status_filter)

        elif status_filter:
            raise ValidationError({
                "status": ["Invalid deposit status"]
            })

        # Search filtering
        if search:
            qs = qs.filter(
                Q(user__mobile__icontains=search) |
                Q(user__name__icontains=search) |
                Q(utr__icontains=search)
            )

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request)
        serializer = AdminDepositSerializer(page, many=True)

        return Response({
            "success": True,
            "count": paginator.page.paginator.count,
            "next": paginator.get_next_link(),
            "previous": paginator.get_previous_link(),
            "results": serializer.data
        })


class AdminDepositApproveView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        note_serializer = AdminNoteSerializer(data=request.data)
        note_serializer.is_valid(raise_exception=True)
        admin_note = note_serializer.validated_data.get('admin_note', '')

        with db_transaction.atomic():
            try:
                deposit = DepositRequest.objects.select_for_update().get(pk=pk)
            except DepositRequest.DoesNotExist:
                raise ValidationError({"detail": ["Deposit request not found"]})

            if deposit.status != 'pending':
                raise ValidationError({
                    "detail": [f"Only pending deposits can be approved. Current status: {deposit.status}"]
                })

            user = User.objects.select_for_update().get(id=deposit.user_id)
            user.wallet_balance += deposit.amount
            user.save(update_fields=['wallet_balance'])

            deposit.status = 'approved'
            deposit.admin_note = admin_note
            deposit.processed_by = request.user
            deposit.processed_at = timezone.now()
            deposit.save()

            Transaction.objects.create(
                user=user,
                type='deposit',
                direction='credit',
                amount=deposit.amount,
                balance_after=user.wallet_balance,
                reference=deposit.utr,
                description=f"Deposit approved - UTR: {deposit.utr}"
            )

        return Response({
            "success": True,
            "message": "Deposit approved successfully",
            "deposit": AdminDepositSerializer(deposit).data,
            "new_balance": str(user.wallet_balance)
        })


class AdminDepositRejectView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        note_serializer = AdminNoteSerializer(data=request.data)
        note_serializer.is_valid(raise_exception=True)
        admin_note = note_serializer.validated_data.get('admin_note', '')

        with db_transaction.atomic():
            try:
                deposit = DepositRequest.objects.select_for_update().get(pk=pk)
            except DepositRequest.DoesNotExist:
                raise ValidationError({"detail": ["Deposit request not found"]})

            if deposit.status != 'pending':
                raise ValidationError({
                    "detail": [f"Only pending deposits can be rejected. Current status: {deposit.status}"]
                })

            deposit.status = 'rejected'
            deposit.admin_note = admin_note
            deposit.processed_by = request.user
            deposit.processed_at = timezone.now()
            deposit.save()

        return Response({
            "success": True,
            "message": "Deposit rejected successfully",
            "deposit": AdminDepositSerializer(deposit).data
        })


class AdminWithdrawalListView(APIView):
    permission_classes = [IsAdminUser]
    pagination_class = StandardPagination

    def get(self, request):
        status_filter = request.query_params.get('status')
        search = request.query_params.get('search')

        qs = WithdrawalRequest.objects.select_related('user', 'processed_by').all()

        # Status filtering
        if status_filter == 'history':
            qs = qs.filter(status__in=['paid', 'rejected'])

        elif status_filter in ['pending', 'paid', 'rejected']:
            qs = qs.filter(status=status_filter)

        elif status_filter:
            raise ValidationError({
                "status": ["Invalid withdrawal status"]
            })

        # Search filtering
        if search:
            qs = qs.filter(
                Q(user__mobile__icontains=search) |
                Q(user__name__icontains=search) |
                Q(upi_id__icontains=search) |
                Q(account_number__icontains=search)
            )

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request)
        serializer = AdminWithdrawalSerializer(page, many=True)

        return Response({
            "success": True,
            "count": paginator.page.paginator.count,
            "next": paginator.get_next_link(),
            "previous": paginator.get_previous_link(),
            "results": serializer.data
        })


class AdminWithdrawalPayView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        note_serializer = AdminNoteSerializer(data=request.data)
        note_serializer.is_valid(raise_exception=True)
        admin_note = note_serializer.validated_data.get('admin_note', '')

        with db_transaction.atomic():
            try:
                withdrawal = WithdrawalRequest.objects.select_for_update().get(pk=pk)
            except WithdrawalRequest.DoesNotExist:
                raise ValidationError({"detail": ["Withdrawal request not found"]})

            if withdrawal.status != 'pending':
                raise ValidationError({
                    "detail": [f"Only pending withdrawals can be marked as paid. Current status: {withdrawal.status}"]
                })

            # Wallet already deducted → only update status
            withdrawal.status = 'paid'
            withdrawal.admin_note = admin_note
            withdrawal.processed_by = request.user
            withdrawal.processed_at = timezone.now()
            withdrawal.save()

        return Response({
            "success": True,
            "message": "Withdrawal marked as paid successfully",
            "withdrawal": AdminWithdrawalSerializer(withdrawal).data
        })


class AdminWithdrawalRejectView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        note_serializer = AdminNoteSerializer(data=request.data)
        note_serializer.is_valid(raise_exception=True)
        admin_note = note_serializer.validated_data.get('admin_note', '')

        with db_transaction.atomic():
            try:
                withdrawal = WithdrawalRequest.objects.select_for_update().get(pk=pk)
            except WithdrawalRequest.DoesNotExist:
                raise ValidationError({"detail": ["Withdrawal request not found"]})

            if withdrawal.status != 'pending':
                raise ValidationError({
                    "detail": [f"Only pending withdrawals can be rejected. Current status: {withdrawal.status}"]
                })

            user = User.objects.select_for_update().get(id=withdrawal.user_id)
            user.wallet_balance += withdrawal.amount
            user.save(update_fields=['wallet_balance'])

            withdrawal.status = 'rejected'
            withdrawal.admin_note = admin_note
            withdrawal.processed_by = request.user
            withdrawal.processed_at = timezone.now()
            withdrawal.save()

            Transaction.objects.create(
                user=user,
                type='withdrawal_refund',
                direction='credit',
                amount=withdrawal.amount,
                balance_after=user.wallet_balance,
                reference=str(withdrawal.id),
                description=f"Withdrawal rejected - Refund of ₹{withdrawal.amount}"
            )

        return Response({
            "success": True,
            "message": "Withdrawal rejected and amount refunded",
            "withdrawal": AdminWithdrawalSerializer(withdrawal).data,
            "new_balance": str(user.wallet_balance)
        })


class AdminQRListView(APIView):
    """
    GET /api/payments/qr/admin/
    List all QR codes (active first)
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        qrs = PaymentQR.objects.all()  # already ordered by -is_active, -updated_at
        serializer = AdminPaymentQRSerializer(qrs, many=True, context={'request': request})

        return Response({
            "success": True,
            "count": qrs.count(),
            "results": serializer.data
        })


class AdminQRCreateView(APIView):
    """
    POST /api/payments/qr/admin/create/
    Create a new QR (always inactive)
    """
    permission_classes = [IsAdminUser]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={
            'multipart/form-data': AdminPaymentQRCreateSerializer
        },
        responses={201: AdminPaymentQRSerializer},
    )

    def post(self, request):
        serializer = AdminPaymentQRCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        qr = serializer.save()

        return Response({
            "success": True,
            "message": "QR code created successfully",
            "qr": AdminPaymentQRSerializer(qr, context={'request': request}).data
        }, status=status.HTTP_201_CREATED)


class AdminQRActivateView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        with db_transaction.atomic():
            # Acquire SQLite write lock without changing updated_at
            updated = PaymentQR.objects.filter(pk=pk).update(
                is_active=models.F('is_active')
            )
            if not updated:
                raise NotFound("QR code not found")

            qr = PaymentQR.objects.get(pk=pk)

            if qr.is_active:
                return Response({
                    "success": True,
                    "message": "QR code is already active",
                    "qr": AdminPaymentQRSerializer(
                        qr, context={'request': request}
                    ).data
                })

            # Deactivate previous active QR
            PaymentQR.objects.filter(is_active=True).update(is_active=False)

            # Activate selected QR
            qr.is_active = True
            qr.save(update_fields=['is_active', 'updated_at'])

        return Response({
            "success": True,
            "message": "QR code activated successfully",
            "qr": AdminPaymentQRSerializer(
                qr, context={'request': request}
            ).data
        })


class AdminQRDeleteView(APIView):
    permission_classes = [IsAdminUser]

    def delete(self, request, pk):
        with db_transaction.atomic():
            try:
                qr = PaymentQR.objects.get(pk=pk)
            except PaymentQR.DoesNotExist:
                raise NotFound("QR code not found")

            if qr.is_active:
                raise ValidationError({
                    "qr": [
                        "This QR code is currently active and cannot be deleted."
                    ]
                })

            image_field = qr.qr_image
            image_name = image_field.name if image_field else None
            storage = image_field.storage if image_name else None

            qr.delete()

            if image_name:
                db_transaction.on_commit(
                    lambda: storage.delete(image_name)
                    if not PaymentQR.objects.filter(
                        qr_image=image_name
                    ).exists()
                    else None
                )

        return Response({
            "success": True,
            "message": "QR code deleted successfully"
        })

