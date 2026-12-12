from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from users.models import User

from .forms import MailingForm
from .models import EmailMessage, Mailing, MailingAttempt
from .services import (
    clear_home_stats,
    complete_expired_mailings,
    get_home_stats,
    home_stats_cache_key,
    send_mailing,
)

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}
LOCMEM_EMAIL = "django.core.mail.backends.locmem.EmailBackend"


@override_settings(CACHES=LOCMEM_CACHE, EMAIL_BACKEND=LOCMEM_EMAIL)
class MailingServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="owner@example.com",
            password="password123",
        )
        self.recipient = Client.objects.create(
            owner=self.user,
            email="client@example.com",
            full_name="Иван Иванов",
        )
        self.message = EmailMessage.objects.create(
            owner=self.user,
            subject="Привет",
            body="Текст письма",
        )
        now = timezone.now()
        self.mailing = Mailing.objects.create(
            owner=self.user,
            message=self.message,
            start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1),
        )
        self.mailing.clients.add(self.recipient)

    @patch("mailings.services.send_mail")
    def test_successful_send_creates_attempt_and_keeps_started(
        self,
        send_mail_mock,
    ):
        result = send_mailing(self.mailing)

        self.assertEqual(result, {"sent": 1, "failed": 0})
        self.assertEqual(send_mail_mock.call_count, 1)
        self.mailing.refresh_from_db()
        self.assertEqual(self.mailing.status, Mailing.STATUS_STARTED)

        attempt = self.mailing.attempts.get()
        self.assertEqual(attempt.status, MailingAttempt.STATUS_SUCCESS)
        self.assertEqual(attempt.server_response, "OK")

    @patch("mailings.services.send_mail")
    def test_failed_send_saves_error(self, send_mail_mock):
        send_mail_mock.side_effect = Exception("SMTP недоступен")

        result = send_mailing(self.mailing)

        self.assertEqual(result, {"sent": 0, "failed": 1})
        self.mailing.refresh_from_db()
        self.assertEqual(self.mailing.status, Mailing.STATUS_STARTED)

        attempt = self.mailing.attempts.get()
        self.assertEqual(attempt.status, MailingAttempt.STATUS_FAILED)
        self.assertIn("SMTP недоступен", attempt.server_response)

    @patch("mailings.services.send_mail")
    def test_send_before_start_does_nothing(self, send_mail_mock):
        self.mailing.start_time = timezone.now() + timedelta(hours=1)
        self.mailing.end_time = timezone.now() + timedelta(hours=2)
        self.mailing.save(update_fields=["start_time", "end_time"])

        result = send_mailing(self.mailing)

        self.assertEqual(result, {"sent": 0, "failed": 0})
        self.assertEqual(send_mail_mock.call_count, 0)
        self.assertEqual(self.mailing.attempts.count(), 0)

    @patch("mailings.services.send_mail")
    def test_send_after_end_marks_completed(self, send_mail_mock):
        now = timezone.now()
        self.mailing.start_time = now - timedelta(hours=2)
        self.mailing.end_time = now - timedelta(hours=1)
        self.mailing.save(update_fields=["start_time", "end_time"])

        result = send_mailing(self.mailing)

        self.assertEqual(result, {"sent": 0, "failed": 0})
        self.assertEqual(send_mail_mock.call_count, 0)
        self.mailing.refresh_from_db()
        self.assertEqual(self.mailing.status, Mailing.STATUS_COMPLETED)

    @patch("mailings.services.send_mail")
    def test_disabled_mailing_is_not_sent(self, send_mail_mock):
        self.mailing.status = Mailing.STATUS_DISABLED
        self.mailing.save(update_fields=["status"])

        result = send_mailing(self.mailing)

        self.assertEqual(result, {"sent": 0, "failed": 0})
        self.assertEqual(send_mail_mock.call_count, 0)

    @patch("mailings.services.send_mail")
    def test_send_clears_home_stats_cache(self, send_mail_mock):
        cache.set(home_stats_cache_key(self.user.pk), {"old": True})

        send_mailing(self.mailing)

        self.assertIsNone(cache.get(home_stats_cache_key(self.user.pk)))


@override_settings(CACHES=LOCMEM_CACHE)
class HomeStatsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="stats@example.com",
            password="password123",
        )
        self.recipient = Client.objects.create(
            owner=self.user,
            email="stats-client@example.com",
            full_name="Пётр Петров",
        )
        self.message = EmailMessage.objects.create(
            owner=self.user,
            subject="Статистика",
            body="Текст",
        )
        now = timezone.now()
        self.mailing = Mailing.objects.create(
            owner=self.user,
            message=self.message,
            start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1),
            status=Mailing.STATUS_STARTED,
        )
        self.mailing.clients.add(self.recipient)
        MailingAttempt.objects.create(
            mailing=self.mailing,
            client=self.recipient,
            status=MailingAttempt.STATUS_SUCCESS,
            server_response="OK",
        )
        MailingAttempt.objects.create(
            mailing=self.mailing,
            client=self.recipient,
            status=MailingAttempt.STATUS_FAILED,
            server_response="Ошибка",
        )

    def test_home_stats_counts_and_cache(self):
        stats = get_home_stats(self.user)

        self.assertEqual(stats["total_mailings"], 1)
        self.assertEqual(stats["active_mailings"], 1)
        self.assertEqual(stats["unique_recipients"], 1)
        self.assertEqual(stats["successful_attempts"], 1)
        self.assertEqual(stats["failed_attempts"], 1)
        self.assertEqual(stats["sent_messages"], 1)
        self.assertIsNotNone(
            cache.get(home_stats_cache_key(self.user.pk)),
        )

    def test_clear_home_stats(self):
        get_home_stats(self.user)

        clear_home_stats(self.user.pk)

        self.assertIsNone(cache.get(home_stats_cache_key(self.user.pk)))

    def test_home_view_has_client_cache_headers(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("max-age=60", response["Cache-Control"])
        self.assertEqual(response["Vary"], "Cookie")


class MailingFormTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="form@example.com",
            password="password123",
        )
        self.recipient = Client.objects.create(
            owner=self.user,
            email="form-client@example.com",
            full_name="Сергей Сергеев",
        )
        self.message = EmailMessage.objects.create(
            owner=self.user,
            subject="Форма",
            body="Текст",
        )

    def test_end_time_must_be_after_start_time(self):
        start = timezone.localtime(timezone.now())
        end = start - timedelta(hours=1)
        form = MailingForm(
            data={
                "start_time": start.strftime("%Y-%m-%dT%H:%M"),
                "end_time": end.strftime("%Y-%m-%dT%H:%M"),
                "message": self.message.pk,
                "clients": [self.recipient.pk],
            },
            user=self.user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("__all__", form.errors)


@override_settings(CACHES=LOCMEM_CACHE)
class CompleteExpiredMailingsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(
            email="refresh-owner@example.com",
            password="password123",
        )
        self.other = User.objects.create_user(
            email="refresh-other@example.com",
            password="password123",
        )
        self.owner_mailing = self.create_mailing(self.owner, "Своя")
        self.other_mailing = self.create_mailing(self.other, "Чужая")

    def create_mailing(self, owner, subject):
        message = EmailMessage.objects.create(
            owner=owner,
            subject=subject,
            body="Текст",
        )
        now = timezone.now()
        mailing = Mailing.objects.create(
            owner=owner,
            message=message,
            start_time=now - timedelta(hours=2),
            end_time=now - timedelta(hours=1),
            status=Mailing.STATUS_STARTED,
        )
        return mailing

    def test_owner_completes_only_own_expired_mailing(self):
        updated = complete_expired_mailings(self.owner)

        self.assertEqual(updated, 1)
        self.owner_mailing.refresh_from_db()
        self.other_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )
        self.assertEqual(
            self.other_mailing.status,
            Mailing.STATUS_STARTED,
        )

    def test_manager_completes_all_expired_mailings(self):
        manager = User.objects.create_user(
            email="refresh-manager@example.com",
            password="password123",
        )
        group = Group.objects.create(name="Менеджеры")
        group.permissions.add(
            Permission.objects.get(codename="view_mailing"),
        )
        manager.groups.add(group)

        updated = complete_expired_mailings(manager)

        self.assertEqual(updated, 2)
        self.owner_mailing.refresh_from_db()
        self.other_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )
        self.assertEqual(
            self.other_mailing.status,
            Mailing.STATUS_COMPLETED,
        )

    def test_refresh_clears_owner_stats_cache(self):
        cache_key = home_stats_cache_key(self.owner.pk)
        cache.set(cache_key, {"old": True})

        complete_expired_mailings(self.owner)

        self.assertIsNone(cache.get(cache_key))

    def test_refresh_button_completes_own_mailing(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse("mailings:mailing_refresh_statuses"),
        )

        self.assertEqual(response.status_code, 302)
        self.owner_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )

    def test_home_auto_completes_expired_mailing(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["active_mailings"], 0)
        self.owner_mailing.refresh_from_db()
        self.other_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )
        self.assertEqual(
            self.other_mailing.status,
            Mailing.STATUS_STARTED,
        )

    def test_list_auto_completes_expired_mailing(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("mailings:mailing_list"))

        self.assertEqual(response.status_code, 200)
        self.owner_mailing.refresh_from_db()
        self.other_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )
        self.assertEqual(
            self.other_mailing.status,
            Mailing.STATUS_STARTED,
        )

    def test_detail_auto_completes_expired_mailing(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse("mailings:mailing_detail", args=[self.owner_mailing.pk]),
        )

        self.assertEqual(response.status_code, 200)
        self.owner_mailing.refresh_from_db()
        self.assertEqual(
            self.owner_mailing.status,
            Mailing.STATUS_COMPLETED,
        )
