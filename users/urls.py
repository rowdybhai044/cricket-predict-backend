from django.urls import path
from .views import (
    SignUpView,
    VerifyOTPView,
    PasswordLoginView,
    SendOTPLoginView,
    ResendOTPView,
    ProfileView,
    ChangePasswordView,
    ForgotPasswordSendOTPView,
    ForgotPasswordResetView,
)

urlpatterns = [
    # Sign Up
    path('signup/', SignUpView.as_view(), name='signup'),

    # Combined Verify OTP (for both signup & login)
    path('verify-otp/', VerifyOTPView.as_view(), name='verify-otp'),

    # Resend OTP
    path('resend-otp/', ResendOTPView.as_view(), name='resend-otp'),

    # Login
    path('login/password/', PasswordLoginView.as_view(), name='password-login'),
    path('login/send-otp/', SendOTPLoginView.as_view(), name='send-otp-login'),

    # Password
    path('change-password/', ChangePasswordView.as_view(), name='change-password'),
    path('forgot-password/send-otp/', ForgotPasswordSendOTPView.as_view(), name='forgot-send-otp'),
    path('forgot-password/reset/', ForgotPasswordResetView.as_view(), name='forgot-reset'),

    # Profile
    path('profile/', ProfileView.as_view(), name='profile'),
]