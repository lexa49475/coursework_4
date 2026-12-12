from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Mailing, MailingAttempt


def send_mailing(mailing):
    """Отправляет созданную рассылку и записывает попытки."""
    # Повторно не отправляем завершённые и отключённые рассылки.
    if mailing.status != Mailing.STATUS_CREATED:
        return {"sent": 0, "failed": 0}

    now = timezone.now()

    if now < mailing.start_time:
        return {"sent": 0, "failed": 0}

    if now > mailing.end_time:
        mailing.status = Mailing.STATUS_COMPLETED
        mailing.save(update_fields=["status", "updated_at"])
        return {"sent": 0, "failed": 0}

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

    mailing.status = Mailing.STATUS_COMPLETED
    mailing.save(update_fields=["status", "updated_at"])

    return {"sent": sent, "failed": failed}
