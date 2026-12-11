from django.test import TestCase

# Create your tests here.

import uuid

from django.test import TestCase
from django.contrib.auth import get_user_model


User = get_user_model()


class UserModelTests(TestCase):

    def test_create_customer(self):
        user = User.objects.create_user(
            username="rahul",
            email="rahul@example.com",
            password="SecurePassword123!",
        )

        self.assertEqual(user.role, User.Role.USER)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("SecurePassword123!"))

    def test_create_provider(self):
        provider = User.objects.create_user(
            username="doctor",
            email="doctor@example.com",
            password="SecurePassword123!",
            role=User.Role.PROVIDER,
        )

        self.assertEqual(provider.role, User.Role.PROVIDER)

    def test_user_id_is_uuid(self):
        user = User.objects.create_user(
            username="testuser",
            password="SecurePassword123!",
        )

        self.assertIsInstance(user.id, uuid.UUID)

    def test_password_is_not_stored_as_plain_text(self):
        user = User.objects.create_user(
            username="secureuser",
            password="MySecretPassword123!",
        )

        self.assertNotEqual(
            user.password,
            "MySecretPassword123!"
        )

        self.assertTrue(
            user.check_password("MySecretPassword123!")
        )

    def test_default_role_is_user(self):
        user = User.objects.create_user(
            username="defaultuser",
            password="SecurePassword123!",
        )

        self.assertEqual(user.role, User.Role.USER)

    def test_string_representation(self):
        user = User.objects.create_user(
            username="kapil",
            password="SecurePassword123!",
        )

        self.assertEqual(
            str(user),
            "kapil (USER)"
        )
