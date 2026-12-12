from datetime import timedelta
from unittest.mock import patch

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
