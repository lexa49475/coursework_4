from django.views.generic import TemplateView

from clients.models import Client
from mailings.models import Mailing


class HomeView(TemplateView):
    """Главная страница со сводкой по рассылкам пользователя."""

    template_name = 'home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        total_mailings = 0
        active_mailings = 0
        unique_recipients = 0

        if self.request.user.is_authenticated:
            mailings = Mailing.objects.filter(owner=self.request.user)

            total_mailings = mailings.count()
            active_mailings = mailings.filter(
                status=Mailing.STATUS_STARTED,
            ).count()
            unique_recipients = (
                Client.objects
                .filter(mailings__owner=self.request.user)
                .distinct()
                .count()
            )

        context.update({
            'total_mailings': total_mailings,
            'active_mailings': active_mailings,
            'unique_recipients': unique_recipients,
        })
        return context