from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.pagination import PageNumberPagination

from drf_spectacular.utils import extend_schema

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Q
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
    ForgotPasswordResetSerializer,

    AdminUserListSerializer,
    AdminUserDetailSerializer,
    AdminUserStatusSerializer,
    AdminCreateSerializer,
    AdminUpdateSerializer,
)

from matches.permissions import IsAdminUser, IsSuperUser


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
        serializer.is_valid(raise_exception=True)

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
        serializer.is_valid(raise_exception=True)

        mobile = serializer.validated_data['mobile']
        password = serializer.validated_data['password']

        user = authenticate(request, username=mobile, password=password)

        if user is None:
            raise ValidationError({"detail": ["Invalid mobile number or password"]})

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
        serializer.is_valid(raise_exception=True)

        mobile = serializer.validated_data['mobile']

        if not User.objects.filter(mobile=mobile).exists():
            raise ValidationError({"mobile": ["Mobile number not registered"]})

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
        serializer.is_valid(raise_exception=True)

        mobile = serializer.validated_data['mobile']
        otp = serializer.validated_data['otp']
        action = serializer.validated_data['action']

        # Decide purpose from action
        if action in ['signup', 'register']:
            purpose = 'signup'
        elif action == 'login':
            purpose = 'login'
        else:
            raise ValidationError({"action": ["Invalid action"]})

        # Fetch OTP with purpose
        try:
            otp_obj = OTP.objects.filter(
                mobile=mobile,
                purpose=purpose,
                is_verified=False
            ).latest('created_at')
        except OTP.DoesNotExist:
            raise ValidationError({"otp": ["OTP not found"]})

        if otp_obj.otp != otp:
            raise ValidationError({"otp": ["Incorrect OTP"]})

        if not otp_obj.is_valid():
            raise ValidationError({"otp": ["OTP has expired. Please request a new one."]})

        # ===================== SIGNUP =====================
        if action in ['signup', 'register']:
            try:
                pending = PendingSignup.objects.get(mobile=mobile)
            except PendingSignup.DoesNotExist:
                raise ValidationError({"detail": ["Signup session expired. Please start registration again."]})

            if pending.is_expired():
                pending.delete()
                raise ValidationError({"detail": ["Signup session expired. Please start registration again."]})

            with transaction.atomic():
                if User.objects.filter(mobile=mobile).exists():
                    pending.delete()
                    raise ValidationError({"mobile": ["Mobile number already registered."]})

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
                raise ValidationError({"mobile": ["User not found"]})

            if not user.is_active:
                raise ValidationError({
                    "detail": ["Your account is inactive. Please contact support."]
                })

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
        serializer.is_valid(raise_exception=True)

        mobile = serializer.validated_data['mobile']
        action = serializer.validated_data['action']

        # ===== Signup =====
        if action in ['signup', 'register']:
            try:
                pending = PendingSignup.objects.get(mobile=mobile)
            except PendingSignup.DoesNotExist:
                raise ValidationError({"detail": ["No active signup session found. Please start registration again."]})

            if pending.is_expired():
                pending.delete()
                raise ValidationError({"detail": ["Signup session expired. Please start registration again."]})

            purpose = 'signup'

        # ===== Login =====
        elif action == 'login':
            if not User.objects.filter(mobile=mobile).exists():
                raise ValidationError({"mobile": ["Mobile number not registered"]})
            purpose = 'login'

        # ===== Forgot Password =====
        elif action == 'forgot_password':
            if not User.objects.filter(mobile=mobile).exists():
                raise ValidationError({"mobile": ["Mobile number not registered"]})
            purpose = 'forgot_password'

        else:
            raise ValidationError({"action": ["Invalid action"]})

        # Cooldown check (30 seconds)
        last_otp = OTP.objects.filter(mobile=mobile, purpose=purpose).order_by('-created_at').first()
        if last_otp:
            seconds_passed = (timezone.now() - last_otp.created_at).total_seconds()
            if seconds_passed < 30:
                raise ValidationError({
                    "detail": [f"Please wait {int(30 - seconds_passed)} seconds before resending OTP."]
                })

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
        serializer.is_valid(raise_exception=True)

        user = request.user
        old_password = serializer.validated_data['old_password']
        new_password = serializer.validated_data['new_password']

        if not user.check_password(old_password):
            raise ValidationError({"old_password": ["Old password is incorrect"]})

        user.set_password(new_password)
        user.save()

        return Response({
            'success': True,
            'message': 'Password changed successfully'
        })


class ForgotPasswordSendOTPView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=ForgotPasswordSendOTPSerializer, responses={200: dict})
    def post(self, request):
        serializer = ForgotPasswordSendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        mobile = serializer.validated_data['mobile']

        if not User.objects.filter(mobile=mobile).exists():
            raise ValidationError({"mobile": ["Mobile number not registered"]})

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
        serializer.is_valid(raise_exception=True)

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
            raise ValidationError({"otp": ["No OTP found for forgot password. Please request a new OTP."]})

        if otp_obj.otp != otp:
            raise ValidationError({"otp": ["Incorrect OTP"]})

        if not otp_obj.is_valid():
            raise ValidationError({"otp": ["OTP has expired. Please request a new one."]})

        try:
            user = User.objects.get(mobile=mobile)
        except User.DoesNotExist:
            raise ValidationError({"mobile": ["User not found"]})

        user.set_password(new_password)
        user.save()

        otp_obj.is_verified = True
        otp_obj.save()

        return Response({
            'success': True,
            'message': 'Password reset successfully'
        })
        

# Admin Views
class StandardPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 50


class AdminUserListView(APIView):
    """GET /api/users/admin/ — Both Admin & Super Admin"""
    permission_classes = [IsAdminUser]
    pagination_class = StandardPagination

    def get(self, request):
        role = request.query_params.get('role')
        is_active = request.query_params.get('is_active')
        search = request.query_params.get('search')

        qs = User.objects.all().order_by('-date_joined')

        if role:
            if role not in ['user', 'admin']:
                raise ValidationError({"role": ["Role must be either 'user' or 'admin'."]})
            qs = qs.filter(role=role)

        if is_active:
            if is_active.lower() not in ['true', 'false']:
                raise ValidationError({"is_active": ["Value must be true or false."]})
            qs = qs.filter(is_active=is_active.lower() == 'true')

        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(mobile__icontains=search))

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request)
        serializer = AdminUserListSerializer(page, many=True)

        return Response({
            "success": True,
            "message": "Users retrieved successfully",
            "count": paginator.page.paginator.count,
            "next": paginator.get_next_link(),
            "previous": paginator.get_previous_link(),
            "results": serializer.data
        })


class AdminUserDetailView(APIView):
    """GET /api/users/admin/<id>/ — Both Admin & Super Admin"""
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            raise NotFound("User not found")

        return Response({
            "success": True,
            "data": AdminUserDetailSerializer(user).data
        })


class AdminUserStatusView(APIView):
    """
    PATCH /api/auth/admin/<id>/status/
    Super Admin only — Activate / Deactivate users and regular admins.
    Super admins cannot be modified.
    """
    permission_classes = [IsSuperUser]

    @extend_schema(
        request=AdminUserStatusSerializer,
        description="Activate or deactivate a normal user or regular admin. Super admin accounts cannot be modified.",
        responses={200: AdminUserDetailSerializer},
    )

    def patch(self, request, pk):
        serializer = AdminUserStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        is_active = serializer.validated_data['is_active']

        try:
            user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            raise NotFound("User not found")

        # Prevent modifying own account
        if user.id == request.user.id:
            raise ValidationError({
                "detail": ["You cannot change your own status."]
            })

        # Prevent modifying any super admin
        if user.is_superuser:
            raise ValidationError({
                "detail": ["You cannot change a super admin's status."]
            })

        user.is_active = is_active
        user.save(update_fields=['is_active'])

        account_type = 'Admin' if user.role == 'admin' else 'User'

        return Response({
            "success": True,
            "message": f"{account_type} {'activated' if is_active else 'deactivated'} successfully",
            "data": AdminUserDetailSerializer(user).data
        })


class AdminCreateView(APIView):
    """POST /api/users/admin/admins/ — Super Admin only"""
    permission_classes = [IsSuperUser]

    @extend_schema(
        request=AdminCreateSerializer,
        description="Create a regular admin account. Cannot create a super admin.",
        responses={201: AdminUserDetailSerializer},
    )

    def post(self, request):
        serializer = AdminCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            admin = User.objects.create_user(
                mobile=data['mobile'],
                password=data['password'],
                name=data['name'],
                date_of_birth=data.get('date_of_birth'),
                role='admin',
                is_staff=True,
                is_superuser=False,   # Never create superuser via API
                is_active=True
            )

        return Response({
            "success": True,
            "message": "Admin created successfully",
            "data": AdminUserDetailSerializer(admin).data
        }, status=201)


class AdminUpdateView(APIView):
    """PATCH /api/users/admin/admins/<id>/ — Super Admin only"""
    permission_classes = [IsSuperUser]

    @extend_schema(
        request=AdminUpdateSerializer,
        description="Update a regular admin's details, password or active status.",
        responses={200: AdminUserDetailSerializer},
    )

    def patch(self, request, pk):
        try:
            admin = User.objects.get(pk=pk, role='admin')
        except User.DoesNotExist:
            raise NotFound("Admin not found")

        if admin.id == request.user.id:
            raise ValidationError({"detail": ["You cannot edit your own account through this endpoint."]})

        if admin.is_superuser:
            raise ValidationError({"detail": ["You cannot modify a super admin account."]})

        serializer = AdminUpdateSerializer(admin, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            if 'name' in data:
                admin.name = data['name']
            if 'mobile' in data:
                admin.mobile = data['mobile']
            if 'date_of_birth' in data:
                admin.date_of_birth = data['date_of_birth']
            if 'is_active' in data:
                admin.is_active = data['is_active']
            if 'password' in data:
                admin.set_password(data['password'])
            admin.save()

        return Response({
            "success": True,
            "message": "Admin updated successfully",
            "data": AdminUserDetailSerializer(admin).data
        })

