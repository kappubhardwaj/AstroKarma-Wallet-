from rest_framework.permissions import BasePermission


class IsUserRole(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "USER"
        )


class IsProviderRole(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "PROVIDER"
        )


class IsSessionParticipant(BasePermission):
    """Allow access only to the session's user or provider."""

    def has_object_permission(self, request, view, obj):
        return request.user in (obj.user, obj.provider)
