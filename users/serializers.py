from rest_framework import serializers
from django.contrib.auth import authenticate
from datetime import date
from .models import User, OTP


class SignUpSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    date_of_birth = serializers.DateField()
    password = serializers.CharField(min_length=6, write_only=True)
    confirm_password = serializers.CharField(min_length=6, write_only=True)  # ← New
    mobile = serializers.CharField(max_length=15)

    def validate_date_of_birth(self, value):
        today = date.today()
        age = today.year - value.year - ((today.month, today.day) < (value.month, value.day))
        if age < 18:
            raise serializers.ValidationError("You must be at least 18 years old to register.")
        return value

    def validate_mobile(self, value):
        if User.objects.filter(mobile=value).exists():
            raise serializers.ValidationError("Mobile number already registered.")
        return value

    def validate(self, data):
        if data['password'] != data['confirm_password']:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return data


class PasswordLoginSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)
    password = serializers.CharField(write_only=True)


class SendOTPLoginSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)


class VerifyOTPSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)
    otp = serializers.CharField(max_length=6)
    action = serializers.ChoiceField(choices=['login', 'signup', 'register'])


class ResendOTPSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)
    action = serializers.ChoiceField(choices=['login', 'signup', 'register', 'forgot_password'])



class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id',
            'mobile',
            'name',
            'date_of_birth',
            'role',
            'is_superuser',
            'wallet_balance',
            'date_joined',
        ]


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(min_length=6, write_only=True)
    confirm_new_password = serializers.CharField(write_only=True)

    def validate(self, data):
        if data['new_password'] != data['confirm_new_password']:
            raise serializers.ValidationError({"confirm_new_password": "New passwords do not match."})
        return data


class ForgotPasswordSendOTPSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)


class ForgotPasswordResetSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=15)
    otp = serializers.CharField(max_length=6)
    new_password = serializers.CharField(min_length=6, write_only=True)
    confirm_new_password = serializers.CharField(write_only=True)

    def validate(self, data):
        if data['new_password'] != data['confirm_new_password']:
            raise serializers.ValidationError({"confirm_new_password": "Passwords do not match."})
        return data


class AdminUserListSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'mobile', 'name', 'date_of_birth', 'role',
            'wallet_balance', 'is_active', 'is_superuser', 'date_joined'
        ]


class AdminUserDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'mobile', 'name', 'date_of_birth', 'role',
            'wallet_balance', 'is_active', 'is_staff', 'is_superuser',
            'date_joined'
        ]


class AdminUserStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class AdminCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    mobile = serializers.CharField(max_length=15)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    password = serializers.CharField(min_length=6, write_only=True)
    confirm_password = serializers.CharField(min_length=6, write_only=True)

    def validate_mobile(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Mobile number is required."
            )

        qs = User.objects.filter(mobile=value)

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                "Mobile number already registered."
            )

        return value

    def validate(self, data):
        if data['password'] != data['confirm_password']:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return data


class AdminUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    mobile = serializers.CharField(max_length=15, required=False)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    password = serializers.CharField(min_length=6, write_only=True, required=False)
    confirm_password = serializers.CharField(min_length=6, write_only=True, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate_mobile(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError("Mobile number is required.")

        qs = User.objects.filter(mobile=value)

        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError("Mobile number already registered.")

        return value

    def validate(self, data):
        if 'password' in data or 'confirm_password' in data:
            if data.get('password') != data.get('confirm_password'):
                raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return data

