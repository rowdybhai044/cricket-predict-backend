from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from datetime import timedelta
from django.db import models
from django.utils import timezone
import random
import string


class UserManager(BaseUserManager):
    def create_user(self, mobile, password=None, **extra_fields):
        if not mobile:
            raise ValueError('Mobile number is required')
        user = self.model(mobile=mobile, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, mobile, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(mobile, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = (
        ('user', 'User'),
        ('admin', 'Admin'),
    )

    mobile = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='user')
    wallet_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = 'mobile'
    REQUIRED_FIELDS = []

    def __str__(self):
        return self.mobile


class OTP(models.Model):
    PURPOSE_CHOICES = (
        ('signup', 'Signup'),
        ('login', 'Login'),
        ('forgot_password', 'Forgot Password'),
    )

    mobile = models.CharField(max_length=15, db_index=True)
    otp = models.CharField(max_length=6)
    purpose = models.CharField(
        max_length=20, 
        choices=PURPOSE_CHOICES
        )
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.mobile} - {self.purpose} - {self.otp}"

    @classmethod
    def generate_otp(cls, mobile, purpose, expiry_minutes=10):
        # Delete only previous OTPs of the same purpose
        cls.objects.filter(mobile=mobile, purpose=purpose, is_verified=False).delete()

        otp_code = ''.join(random.choices(string.digits, k=6))
        expires_at = timezone.now() + timezone.timedelta(minutes=expiry_minutes)

        return cls.objects.create(
            mobile=mobile,
            otp=otp_code,
            purpose=purpose,
            expires_at=expires_at
        )

    def is_valid(self):
        return (not self.is_verified) and (timezone.now() <= self.expires_at)


def default_signup_expiry():
    return timezone.now() + timedelta(minutes=15)


class PendingSignup(models.Model):
    mobile = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)
    date_of_birth = models.DateField()
    password = models.CharField(max_length=128)  # stores hashed password
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=default_signup_expiry)

    def __str__(self):
        return self.mobile

    def is_expired(self):
        return timezone.now() > self.expires_at