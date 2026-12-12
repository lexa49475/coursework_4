from datetime import timedelta

from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from mailings.models import EmailMessage, Mailing

from .models import User

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}
LOCMEM_EMAIL = "django.core.mail.backends.locmem.EmailBackend"


@override_settings(CACHES=LOCMEM_CACHE, EMAIL_BACKEND=LOCMEM_EMAIL)
class RegistrationTests(TestCase):
    def test_registration_creates_inactive_user_and_sends_email(self):
        response = self.client.post(
            reverse("register"),
            {
                "email": "new@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_active)
        self.assertTrue(user.email_verification_token)
        self.assertEqual(len(user.email_verification_token), 43)
        self.assertEqual(len(mail.outbox), 1)

    def test_email_verification_activates_user(self):
        user = User.objects.create_user(
            email="verify@example.com",
            password="StrongPassword123!",
            is_active=False,
            email_verification_token="test-token",
        )

        response = self.client.get(
            reverse("verify_email", args=[user.email_verification_token]),
        )

        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.email_verification_token, "")

    def test_user_can_login(self):
        User.objects.create_user(
            email="login@example.com",
            password="StrongPassword123!",
        )

        response = self.client.post(
            reverse("login"),
            {
                "username": "login@example.com",
                "password": "StrongPassword123!",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)


@override_settings(CACHES=LOCMEM_CACHE)
class AccessTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com",
            password="password123",
        )
        self.other = User.objects.create_user(
            email="other@example.com",
            password="password123",
        )
        self.manager = User.objects.create_user(
            email="manager@example.com",
            password="password123",
        )

        group = Group.objects.create(name="Менеджеры")
        group.permissions.add(
            Permission.objects.get(codename="view_client"),
            Permission.objects.get(codename="view_mailing"),
            Permission.objects.get(codename="can_block_user"),
            Permission.objects.get(codename="can_disable_mailing"),
        )
        self.manager.groups.add(group)

        self.owner_client = Client.objects.create(
            owner=self.owner,
            email="owner-client@example.com",
            full_name="Владелец Клиент",
        )
        self.other_client = Client.objects.create(
            owner=self.other,
            email="other-client@example.com",
            full_name="Другой Клиент",
        )
        self.owner_mailing = self.create_mailing(
            self.owner,
            "Рассылка владельца",
        )
        self.other_mailing = self.create_mailing(
            self.other,
            "Чужая рассылка",
        )

    def create_mailing(self, owner, subject):
        message = EmailMessage.objects.create(
            owner=owner,
            subject=subject,
            body="Текст",
        )
        now = timezone.now()
        return Mailing.objects.create(
            owner=owner,
            message=message,
            start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1),
        )

    def test_owner_sees_only_own_clients(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("clients:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.owner_client.email)
        self.assertNotContains(response, self.other_client.email)

    def test_owner_cannot_open_other_client(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse("clients:detail", args=[self.other_client.pk]),
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_sees_all_clients_and_mailings(self):
        self.client.force_login(self.manager)

        clients_response = self.client.get(reverse("clients:list"))
        mailings_response = self.client.get(reverse("mailings:mailing_list"))

        self.assertContains(clients_response, self.owner_client.email)
        self.assertContains(clients_response, self.other_client.email)
        self.assertContains(
            mailings_response,
            self.owner_mailing.message.subject,
        )
        self.assertContains(
            mailings_response,
            self.other_mailing.message.subject,
        )

    def test_manager_cannot_update_other_client(self):
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("clients:update", args=[self.other_client.pk]),
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_cannot_delete_other_mailing(self):
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("mailings:mailing_delete", args=[self.other_mailing.pk]),
        )

        self.assertEqual(response.status_code, 404)

    def test_manager_can_disable_other_mailing(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("mailings:mailing_disable", args=[self.other_mailing.pk]),
        )

        self.assertEqual(response.status_code, 302)
        self.other_mailing.refresh_from_db()
        self.assertEqual(
            self.other_mailing.status,
            Mailing.STATUS_DISABLED,
        )

    def test_regular_user_cannot_disable_mailing(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse("mailings:mailing_disable", args=[self.other_mailing.pk]),
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_can_block_and_unblock_user(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("manager_user_toggle", args=[self.other.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_active)

        self.client.post(
            reverse("manager_user_toggle", args=[self.other.pk]),
        )
        self.other.refresh_from_db()
        self.assertTrue(self.other.is_active)

    def test_manager_cannot_block_self(self):
        self.client.force_login(self.manager)

        self.client.post(
            reverse("manager_user_toggle", args=[self.manager.pk]),
        )

        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

    def test_regular_user_cannot_open_manager_page(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("manager_user_list"))

        self.assertEqual(response.status_code, 403)
