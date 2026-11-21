from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import extend_schema
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from datetime import timedelta

from .models import User, OTP, PendingSignup 
from .serializers import (
    SignUpSerializer,
    PasswordLoginSerializer,
    SendOTPLoginSerializer,
    VerifyOTPSerializer,
    ResendOTPSerializer,
    UserSerializer,
    ChangePasswordSerializer,
    ForgotPasswordSendOTPSerializer,
    ForgotPasswordResetSerializer
)


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        'refresh': str(refresh),
        'access': str(refresh.access_token),
    }


# ------------------- SIGN UP -------------------

class SignUpView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=SignUpSerializer, responses={200: dict})
    def post(self, request):
        serializer = SignUpSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        mobile = data['mobile']

        # Remove any old pending signup
        PendingSignup.objects.filter(mobile=mobile).delete()

        # Create pending signup (valid for 15 minutes)
        PendingSignup.objects.create(
            mobile=mobile,
            name=data['name'],
            date_of_birth=data['date_of_birth'],
            password=make_password(data['password']),
            expires_at=timezone.now() + timedelta(minutes=15)
        )

        # Generate OTP
        otp_obj = OTP.generate_otp(mobile, purpose='signup')

        # Only for development
        print(f"\n{'='*40}")
        print(f"SIGNUP OTP for {mobile} is: {otp_obj.otp}")
        print(f"{'='*40}\n")

        return Response({
            'success': True,
            'message': 'OTP sent successfully. Please verify to complete registration.',
            'mobile': mobile
        }, status=status.HTTP_200_OK)


# ------------------- LOGIN -------------------

class PasswordLoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=PasswordLoginSerializer, responses={200: dict})
    def post(self, request):
        serializer = PasswordLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mobile = serializer.validated_data['mobile']
        password = serializer.validated_data['password']

        user = authenticate(request, username=mobile, password=password)

        if user is None:
            return Response({'success': False, 'message': 'Invalid mobile number or password'}, status=400)

        tokens = get_tokens_for_user(user)

        return Response({
            'success': True,
            'message': 'Login successful',
            'tokens': tokens,
            'user': UserSerializer(user).data
        })


class SendOTPLoginView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=SendOTPLoginSerializer, responses={200: dict})
    def post(self, request):
        serializer = SendOTPLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mobile = serializer.validated_data['mobile']

        if not User.objects.filter(mobile=mobile).exists():
            return Response({'success': False, 'message': 'Mobile number not registered'}, status=400)

        otp_obj = OTP.generate_otp(mobile, purpose='login')

        print(f"\n{'='*40}")
        print(f"LOGIN OTP for {mobile} is: {otp_obj.otp}")
        print(f"{'='*40}\n")

        return Response({
            'success': True,
            'message': 'OTP sent successfully',
            'mobile': mobile
        })


class VerifyOTPView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=VerifyOTPSerializer, responses={200: dict})
    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mobile = serializer.validated_data['mobile']
        otp = serializer.validated_data['otp']
        action = serializer.validated_data['action']

        # Decide purpose from action
        if action in ['signup', 'register']:
            purpose = 'signup'
        elif action == 'login':
            purpose = 'login'
        else:
            return Response({'success': False, 'message': 'Invalid action'}, status=400)

        # Fetch OTP with purpose
        try:
            otp_obj = OTP.objects.filter(
                mobile=mobile,
                purpose=purpose,
                is_verified=False
            ).latest('created_at')
        except OTP.DoesNotExist:
            return Response({'success': False, 'message': 'OTP not found'}, status=400)

        if not otp_obj.is_valid() or otp_obj.otp != otp:
            return Response({'success': False, 'message': 'Invalid or expired OTP'}, status=400)

        # ===================== SIGNUP =====================
        if action in ['signup', 'register']:
            try:
                pending = PendingSignup.objects.get(mobile=mobile)
            except PendingSignup.DoesNotExist:
                return Response({
                    'success': False,
                    'message': 'Signup session expired. Please start registration again.'
                }, status=400)

            if pending.is_expired():
                pending.delete()
                return Response({
                    'success': False,
                    'message': 'Signup session expired. Please start registration again.'
                }, status=400)

            with transaction.atomic():
                if User.objects.filter(mobile=mobile).exists():
                    pending.delete()
                    return Response({
                        'success': False,
                        'message': 'Mobile number already registered.'
                    }, status=400)

                user = User(
                    mobile=mobile,
                    name=pending.name,
                    date_of_birth=pending.date_of_birth,
                )
                user.password = pending.password
                user.save()

                pending.delete()
                otp_obj.is_verified = True
                otp_obj.save()

            tokens = get_tokens_for_user(user)

            return Response({
                'success': True,
                'message': 'Account created successfully',
                'action': 'signup',
                'tokens': tokens,
                'user': UserSerializer(user).data
            }, status=status.HTTP_201_CREATED)

        # ===================== LOGIN =====================
        elif action == 'login':
            try:
                user = User.objects.get(mobile=mobile)
            except User.DoesNotExist:
                return Response({'success': False, 'message': 'User not found'}, status=400)

            otp_obj.is_verified = True
            otp_obj.save()

            tokens = get_tokens_for_user(user)

            return Response({
                'success': True,
                'message': 'Login successful',
                'action': 'login',
                'tokens': tokens,
                'user': UserSerializer(user).data
            })


class ResendOTPView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=ResendOTPSerializer, responses={200: dict})
    def post(self, request):
        serializer = ResendOTPSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        mobile = serializer.validated_data['mobile']
        action = serializer.validated_data['action']

        # ===== Signup =====
        if action in ['signup', 'register']:
            try:
                pending = PendingSignup.objects.get(mobile=mobile)
            except PendingSignup.DoesNotExist:
                return Response({
                    'success': False,
                    'message': 'No active signup session found. Please start registration again.'
                }, status=400)

            if pending.is_expired():
                pending.delete()
                return Response({
                    'success': False,
                    'message': 'Signup session expired. Please start registration again.'
                }, status=400)

            purpose = 'signup'

        # ===== Login =====
        elif action == 'login':
            if not User.objects.filter(mobile=mobile).exists():
                return Response({
                    'success': False,
                    'message': 'Mobile number not registered'
                }, status=400)

            purpose = 'login'

        # ===== Forgot Password =====
        elif action == 'forgot_password':
            if not User.objects.filter(mobile=mobile).exists():
                return Response({
                    'success': False,
                    'message': 'Mobile number not registered'
                }, status=400)

            purpose = 'forgot_password'

        else:
            return Response({'success': False, 'message': 'Invalid action'}, status=400)

        # Cooldown check (30 seconds)
        last_otp = OTP.objects.filter(mobile=mobile, purpose=purpose).order_by('-created_at').first()
        if last_otp:
            seconds_passed = (timezone.now() - last_otp.created_at).total_seconds()
            if seconds_passed < 30:
                return Response({
                    'success': False,
                    'message': f'Please wait {int(30 - seconds_passed)} seconds before resending OTP.'
                }, status=400)

        # Generate new OTP
        otp_obj = OTP.generate_otp(mobile, purpose=purpose)

        print(f"\n{'='*40}")
        print(f"RESEND OTP ({purpose}) for {mobile} is: {otp_obj.otp}")
        print(f"{'='*40}\n")

        return Response({
            'success': True,
            'message': 'OTP resent successfully',
            'mobile': mobile,
            'action': action
        })


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            'success': True,
            'user': UserSerializer(request.user).data
        })


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ChangePasswordSerializer, responses={200: dict})
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        user = request.user
        old_password = serializer.validated_data['old_password']
        new_password = serializer.validated_data['new_password']

        if not user.check_password(old_password):
            return Response({'success': False, 'message': 'Old password is incorrect'}, status=400)

        user.set_password(new_password)
        user.save()

        return Response({'success': True, 'message': 'Password changed successfully'})


class ForgotPasswordSendOTPView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=ForgotPasswordSendOTPSerializer, responses={200: dict})
    def post(self, request):
        serializer = ForgotPasswordSendOTPSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        mobile = serializer.validated_data['mobile']

        if not User.objects.filter(mobile=mobile).exists():
            return Response({'success': False, 'message': 'Mobile number not registered'}, status=400)

        otp_obj = OTP.generate_otp(mobile, purpose='forgot_password')

        print(f"\n{'='*40}")
        print(f"FORGOT PASSWORD OTP for {mobile} is: {otp_obj.otp}")
        print(f"{'='*40}\n")

        return Response({
            'success': True,
            'message': 'OTP sent successfully',
            'mobile': mobile
        })


class ForgotPasswordResetView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=ForgotPasswordResetSerializer, responses={200: dict})
    def post(self, request):
        serializer = ForgotPasswordResetSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        mobile = serializer.validated_data['mobile']
        otp = serializer.validated_data['otp']
        new_password = serializer.validated_data['new_password']

        try:
            otp_obj = OTP.objects.filter(
                mobile=mobile,
                purpose='forgot_password',
                is_verified=False
            ).latest('created_at')
        except OTP.DoesNotExist:
            return Response({
                'success': False,
                'message': 'No OTP found for forgot password. Please request a new OTP.'
            }, status=400)

        if otp_obj.otp != otp:
            return Response({
                'success': False,
                'message': 'Incorrect OTP'
            }, status=400)

        if not otp_obj.is_valid():
            return Response({
                'success': False,
                'message': 'OTP has expired. Please request a new one.'
            }, status=400)

        try:
            user = User.objects.get(mobile=mobile)
        except User.DoesNotExist:
            return Response({'success': False, 'message': 'User not found'}, status=400)

        user.set_password(new_password)
        user.save()

        otp_obj.is_verified = True
        otp_obj.save()

        return Response({'success': True, 'message': 'Password reset successfully'})
