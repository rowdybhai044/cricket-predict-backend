from django.contrib import admin
from django.utils import timezone
from django.db import transaction as db_transaction
from .models import DepositRequest, WithdrawalRequest, PaymentQR
from wallet.models import Transaction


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
        for deposit in queryset.filter(status='pending'):
            with db_transaction.atomic():
                user = deposit.user
                user.wallet_balance += deposit.amount
                user.save(update_fields=['wallet_balance'])

                deposit.status = 'approved'
                deposit.processed_by = request.user
                deposit.processed_at = timezone.now()
                deposit.save()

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
    actions = ['mark_as_paid', 'reject_withdrawals']

    @admin.action(description="Mark as Paid (Debit Wallet)")
    def mark_as_paid(self, request, queryset):
        count = 0
        for withdrawal in queryset.filter(status='pending'):
            user = withdrawal.user
            if user.wallet_balance < withdrawal.amount:
                continue

            with db_transaction.atomic():
                user.wallet_balance -= withdrawal.amount
                user.save(update_fields=['wallet_balance'])

                withdrawal.status = 'paid'
                withdrawal.processed_by = request.user
                withdrawal.processed_at = timezone.now()
                withdrawal.save()

                Transaction.objects.create(
                    user=user,
                    type='withdrawal',
                    amount=withdrawal.amount,
                    balance_after=user.wallet_balance,
                    reference=str(withdrawal.id),
                    description=f"Withdrawal paid via {withdrawal.method}"
                )
                count += 1
        self.message_user(request, f"{count} withdrawal(s) marked as paid.")

    @admin.action(description="Reject selected withdrawals")
    def reject_withdrawals(self, request, queryset):
        updated = queryset.filter(status='pending').update(
            status='rejected',
            processed_by=request.user,
            processed_at=timezone.now()
        )
        self.message_user(request, f"{updated} withdrawal(s) rejected.")


@admin.register(PaymentQR)
class PaymentQRAdmin(admin.ModelAdmin):
    list_display = ('title', 'upi_id', 'is_active', 'updated_at')
    list_filter = ('is_active',)