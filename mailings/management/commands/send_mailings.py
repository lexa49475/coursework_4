from django.core.management.base import BaseCommand

from mailings.models import Mailing
from mailings.services import send_mailing


class Command(BaseCommand):
    help = "Отправляет созданные рассылки, время которых уже наступило"

    def handle(self, *args, **options):
        mailings = Mailing.objects.filter(status=Mailing.STATUS_CREATED)

        total_sent = 0
        total_failed = 0

        for mailing in mailings:
            result = send_mailing(mailing)
            total_sent += result["sent"]
            total_failed += result["failed"]

            self.stdout.write(
                f"Рассылка #{mailing.pk}: "
                f"отправлено {result['sent']}, "
                f"ошибок {result['failed']}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Итого отправлено: {total_sent}, ошибок: {total_failed}"
            )
        )
