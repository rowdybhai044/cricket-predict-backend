from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, OTP


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('mobile', 'name', 'role', 'wallet_balance', 'is_active', 'date_joined')
    list_filter = ('role', 'is_active')
    search_fields = ('mobile', 'name')
    ordering = ('-date_joined',)

    fieldsets = (
        (None, {'fields': ('mobile', 'password')}),
        ('Personal', {'fields': ('name', 'role', 'wallet_balance')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('mobile', 'name', 'role', 'password1', 'password2'),
        }),
    )


@admin.register(OTP)
class OTPAdmin(admin.ModelAdmin):
    list_display = ('mobile', 'otp', 'is_verified', 'created_at', 'expires_at')
    search_fields = ('mobile',)