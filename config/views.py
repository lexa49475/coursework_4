from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_control
from django.views.decorators.vary import vary_on_cookie
from django.views.generic import TemplateView

from mailings.services import complete_expired_mailings, get_home_stats


@method_decorator(vary_on_cookie, name="dispatch")
@method_decorator(cache_control(private=True, max_age=60), name="dispatch")
class HomeView(TemplateView):
    """Главная страница со сводкой по рассылкам пользователя."""

    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        if self.request.user.is_authenticated:
            # Перед выводом статистики завершаем просроченные рассылки.
            complete_expired_mailings(self.request.user)
            context.update(get_home_stats(self.request.user))
        else:
            context.update(
                {
                    "total_mailings": 0,
                    "active_mailings": 0,
                    "unique_recipients": 0,
                    "successful_attempts": 0,
                    "failed_attempts": 0,
                    "sent_messages": 0,
                }
            )

        return context
