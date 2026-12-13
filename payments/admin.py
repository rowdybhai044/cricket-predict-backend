from django.contrib import admin
from django.utils import timezone
from django.db import transaction as db_transaction
from .models import DepositRequest, WithdrawalRequest, PaymentQR
from wallet.models import Transaction
from users.models import User


@admin.register(DepositRequest)
class DepositRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'amount', 'utr', 'status', 'created_at', 'processed_at')
    list_filter = ('status',)
    search_fields = ('user__mobile', 'utr')
    readonly_fields = ('created_at', 'processed_at')
    actions = ['approve_deposits', 'reject_deposits']

    @admin.action(description="Approve selected deposits (Credit Wallet)")
    def approve_deposits(self, request, queryset):
        count = 0
        for deposit_id in queryset.values_list('id', flat=True):
            with db_transaction.atomic():

                # Lock and recheck the deposit request
                deposit = (
                    DepositRequest.objects
                    .select_for_update()
                    .filter(id=deposit_id, status='pending')
                    .first()
                )

                if not deposit:
                    continue

                # Lock the user's wallet row
                user = User.objects.select_for_update().get(
                    pk=deposit.user_id
                )

                # Credit wallet
                user.wallet_balance += deposit.amount
                user.save(update_fields=['wallet_balance'])

                deposit.status = 'approved'
                deposit.processed_by = request.user
                deposit.processed_at = timezone.now()
                deposit.save(update_fields=[
                    'status',
                    'processed_by',
                    'processed_at'
                ])

                # Create transaction history
                Transaction.objects.create(
                    user=user,
                    type='deposit',
                    amount=deposit.amount,
                    balance_after=user.wallet_balance,
                    reference=deposit.utr,
                    description=f"Deposit approved - UTR: {deposit.utr}"
                )
                count += 1
        self.message_user(request, f"{count} deposit(s) approved and wallet credited.")

    @admin.action(description="Reject selected deposits")
    def reject_deposits(self, request, queryset):
        updated = queryset.filter(status='pending').update(
            status='rejected',
            processed_by=request.user,
            processed_at=timezone.now()
        )
        self.message_user(request, f"{updated} deposit(s) rejected.")


@admin.register(WithdrawalRequest)
class WithdrawalRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'amount', 'method', 'status', 'created_at', 'processed_at')
    list_filter = ('status', 'method')
    search_fields = ('user__mobile', 'upi_id', 'account_number')
    readonly_fields = ('created_at', 'processed_at')
    actions = ['mark_as_paid', 'reject_withdrawals']   # ← Important

    fieldsets = (
        (None, {
            'fields': ('user', 'amount', 'method', 'status')
        }),
        ('UPI Details', {
            'fields': ('upi_id',),
            'classes': ('collapse',)
        }),
        ('Bank Details', {
            'fields': ('bank_name', 'account_number', 'ifsc_code', 'account_holder_name'),
            'classes': ('collapse',)
        }),
        ('Admin', {
            'fields': ('admin_note', 'processed_by', 'processed_at')
        }),
    )

    @admin.action(description="Mark as Paid")
    def mark_as_paid(self, request, queryset):
        count = 0

        for withdrawal_id in queryset.values_list('id', flat=True):
            with db_transaction.atomic():
                withdrawal = (
                    WithdrawalRequest.objects
                    .select_for_update()
                    .filter(id=withdrawal_id, status='pending')
                    .first()
                )

                if not withdrawal:
                    continue

                withdrawal.status = 'paid'
                withdrawal.processed_by = request.user
                withdrawal.processed_at = timezone.now()
                withdrawal.save(update_fields=[
                    'status', 'processed_by', 'processed_at'
                ])

                count += 1

        self.message_user(
            request,
            f"{count} withdrawal(s) marked as paid."
        )

    @admin.action(description="Reject selected withdrawals (Refund)")
    def reject_withdrawals(self, request, queryset):
        count = 0

        for withdrawal_id in queryset.values_list('id', flat=True):
            with db_transaction.atomic():
                withdrawal = (
                    WithdrawalRequest.objects
                    .select_for_update()
                    .filter(id=withdrawal_id, status='pending')
                    .first()
                )

                if not withdrawal:
                    continue

                user = User.objects.select_for_update().get(pk=withdrawal.user_id)

                user.wallet_balance += withdrawal.amount
                user.save(update_fields=['wallet_balance'])

                withdrawal.status = 'rejected'
                withdrawal.processed_by = request.user
                withdrawal.processed_at = timezone.now()
                withdrawal.save(update_fields=[
                    'status', 'processed_by', 'processed_at'
                ])

                Transaction.objects.create(
                    user=user,
                    type='withdrawal_refund',
                    direction='credit',
                    amount=withdrawal.amount,
                    balance_after=user.wallet_balance,
                    reference=str(withdrawal.id),
                    description=(
                        f"Withdrawal rejected - Refund of ₹{withdrawal.amount}"
                    )
                )

                count += 1

        self.message_user(
            request,
            f"{count} withdrawal(s) rejected and refunded."
        )


@admin.register(PaymentQR)
class PaymentQRAdmin(admin.ModelAdmin):
    list_display = ('title', 'upi_id', 'is_active', 'updated_at')
    list_filter = ('is_active',)