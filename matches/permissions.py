from rest_framework.permissions import BasePermission


class IsAdminUser(BasePermission):
    """Regular Admin or Super Admin"""
    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and getattr(user, 'role', None) == 'admin'
        )


class IsSuperUser(BasePermission):
    """Only Super Admin"""
    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_superuser
            and user.is_staff
            and getattr(user, 'role', None) == 'admin'
        )

