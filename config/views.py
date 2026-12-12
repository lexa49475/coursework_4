from django.db.models import Count, Q
from django.views.generic import TemplateView

from clients.models import Client
from mailings.models import Mailing, MailingAttempt


class HomeView(TemplateView):
    """Главная страница со сводкой по рассылкам пользователя."""

    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        total_mailings = 0
        active_mailings = 0
        unique_recipients = 0
        successful_attempts = 0
        failed_attempts = 0
        sent_messages = 0

        if self.request.user.is_authenticated:
            mailings = Mailing.objects.filter(owner=self.request.user)

            total_mailings = mailings.count()
            active_mailings = mailings.filter(
                status=Mailing.STATUS_STARTED,
            ).count()
            unique_recipients = (
                Client.objects.filter(mailings__owner=self.request.user)
                .distinct()
                .count()
            )

            attempts = MailingAttempt.objects.filter(
                mailing__owner=self.request.user
            )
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
            # Каждая успешная попытка — одно отправленное сообщение.
            sent_messages = successful_attempts

        context.update(
            {
                "total_mailings": total_mailings,
                "active_mailings": active_mailings,
                "unique_recipients": unique_recipients,
                "successful_attempts": successful_attempts,
                "failed_attempts": failed_attempts,
                "sent_messages": sent_messages,
            }
        )
        return context
