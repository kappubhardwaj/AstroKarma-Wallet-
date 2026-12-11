
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):

    model = User

    list_display = (
        "username",
        "email",
        "role",
        "is_active",
        "is_staff",
    )

    list_filter = (
        "role",
        "is_active",
        "is_staff",
    )

    search_fields = (
        "username",
        "email",
    )

    ordering = ("username",)

    fieldsets = UserAdmin.fieldsets + (
        (
            "Application Details",
            {
                "fields": ("role",)
            },
        ),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "Application Details",
            {
                "fields": ("role",)
            },
        ),
    )
