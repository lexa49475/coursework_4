from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Count, Q
from django.utils import timezone

from clients.models import Client

from .models import Mailing, MailingAttempt

HOME_STATS_CACHE_TTL = 60 * 5


def home_stats_cache_key(user_id):
    """Ключ кеша главной страницы конкретного пользователя."""
    return f"home_stats_{user_id}"


def clear_home_stats(user_id):
    """Сбрасывает кеш главной страницы пользователя."""
    cache.delete(home_stats_cache_key(user_id))


def get_home_stats(user):
    """Возвращает счётчики главной с кешированием на 5 минут."""
    cache_key = home_stats_cache_key(user.pk)
    stats = cache.get(cache_key)

    if stats is not None:
        return stats

    mailings = Mailing.objects.filter(owner=user)
    attempts = MailingAttempt.objects.filter(mailing__owner=user)

    attempt_totals = attempts.aggregate(
        successful=Count(
            "id",
            filter=Q(status=MailingAttempt.STATUS_SUCCESS),
        ),
        failed=Count(
            "id",
            filter=Q(status=MailingAttempt.STATUS_FAILED),
        ),
    )
    successful_attempts = attempt_totals["successful"]
    failed_attempts = attempt_totals["failed"]

    stats = {
        "total_mailings": mailings.count(),
        "active_mailings": mailings.filter(
            status=Mailing.STATUS_STARTED,
        ).count(),
        "unique_recipients": (
            Client.objects.filter(mailings__owner=user)
            .distinct()
            .count()
        ),
        "successful_attempts": successful_attempts,
        "failed_attempts": failed_attempts,
        # Каждая успешная попытка — одно отправленное сообщение.
        "sent_messages": successful_attempts,
    }
    cache.set(cache_key, stats, HOME_STATS_CACHE_TTL)
    return stats


def complete_expired_mailings(user):
    """Завершает просроченные рассылки, доступные пользователю."""
    now = timezone.now()
    queryset = Mailing.objects.filter(
        status__in=(
            Mailing.STATUS_CREATED,
            Mailing.STATUS_STARTED,
        ),
        end_time__lt=now,
    )

    if not user.has_perm("mailings.view_mailing"):
        queryset = queryset.filter(owner=user)

    owner_ids = list(
        queryset.values_list("owner_id", flat=True).distinct()
    )
    updated = queryset.update(
        status=Mailing.STATUS_COMPLETED,
        updated_at=now,
    )

    for owner_id in owner_ids:
        clear_home_stats(owner_id)

    return updated


def send_mailing(mailing):
    """Отправляет созданную рассылку и записывает попытки."""
    # Отправляем только созданные и уже запущенные рассылки.
    if mailing.status not in (
        Mailing.STATUS_CREATED,
        Mailing.STATUS_STARTED,
    ):
        return {"sent": 0, "failed": 0}

    now = timezone.now()

    if now < mailing.start_time:
        return {"sent": 0, "failed": 0}

    if now > mailing.end_time:
        mailing.status = Mailing.STATUS_COMPLETED
        mailing.save(update_fields=["status", "updated_at"])
        clear_home_stats(mailing.owner_id)
        return {"sent": 0, "failed": 0}

    if mailing.status == Mailing.STATUS_CREATED:
        mailing.status = Mailing.STATUS_STARTED
        mailing.save(update_fields=["status", "updated_at"])

    sent = 0
    failed = 0

    for client in mailing.clients.all():
        try:
            send_mail(
                subject=mailing.message.subject,
                message=mailing.message.body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[client.email],
                fail_silently=False,
            )
        except Exception as error:
            MailingAttempt.objects.create(
                mailing=mailing,
                client=client,
                status=MailingAttempt.STATUS_FAILED,
                server_response=str(error),
            )
            failed += 1
        else:
            MailingAttempt.objects.create(
                mailing=mailing,
                client=client,
                status=MailingAttempt.STATUS_SUCCESS,
                server_response="OK",
            )
            sent += 1

    # Если отправка закончилась после end_time, сразу завершаем рассылку.
    if timezone.now() > mailing.end_time:
        mailing.status = Mailing.STATUS_COMPLETED
        mailing.save(update_fields=["status", "updated_at"])

    clear_home_stats(mailing.owner_id)

    return {"sent": sent, "failed": failed}
