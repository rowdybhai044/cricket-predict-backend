from rest_framework import serializers
from .models import DepositRequest, WithdrawalRequest, PaymentQR


class PaymentQRSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentQR
        fields = ['id', 'title', 'qr_image', 'upi_id']


class DepositRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = DepositRequest
        fields = ['id', 'amount', 'utr', 'screenshot', 'status', 'created_at']
        read_only_fields = ['status', 'created_at']


class CreateDepositSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    utr = serializers.CharField(max_length=50)
    screenshot = serializers.ImageField(required=False, allow_null=True)


class WithdrawalRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = WithdrawalRequest
        fields = [
            'id', 'amount', 'method', 'upi_id',
            'bank_name', 'account_number', 'ifsc_code',
            'account_holder_name', 'status', 'created_at'
        ]
        read_only_fields = ['status', 'created_at']


class CreateWithdrawalSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.ChoiceField(choices=['upi', 'bank'])
    upi_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    bank_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    account_number = serializers.CharField(max_length=30, required=False, allow_blank=True)
    confirm_account_number = serializers.CharField(max_length=30, required=False, allow_blank=True)
    ifsc_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    account_holder_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
