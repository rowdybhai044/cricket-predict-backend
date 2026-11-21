from django.contrib import admin
from .models import Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('user', 'type', 'amount', 'balance_after', 'reference', 'created_at')
    list_filter = ('type',)
    search_fields = ('user__mobile', 'reference')