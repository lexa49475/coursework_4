from django.contrib import messages
from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from .forms import EmailMessageForm, MailingForm
from .models import EmailMessage, Mailing
from .services import (
    clear_home_stats,
    complete_expired_mailings,
    send_mailing,
)


class MessageListView(LoginRequiredMixin, ListView):
    model = EmailMessage
    template_name = "mailings/message_list.html"
    context_object_name = "email_messages"

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageDetailView(LoginRequiredMixin, DetailView):
    model = EmailMessage
    template_name = "mailings/message_detail.html"
    context_object_name = "email_message"

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageCreateView(LoginRequiredMixin, CreateView):
    model = EmailMessage
    form_class = EmailMessageForm
    template_name = "mailings/message_form.html"
    success_url = reverse_lazy("mailings:message_list")

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)


class MessageUpdateView(LoginRequiredMixin, UpdateView):
    model = EmailMessage
    form_class = EmailMessageForm
    template_name = "mailings/message_form.html"
    success_url = reverse_lazy("mailings:message_list")

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageDeleteView(LoginRequiredMixin, DeleteView):
    model = EmailMessage
    template_name = "mailings/message_confirm_delete.html"
    success_url = reverse_lazy("mailings:message_list")

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MailingListView(LoginRequiredMixin, ListView):
    model = Mailing
    template_name = "mailings/mailing_list.html"
    context_object_name = "mailings"

    def get_queryset(self):
        # Обновляем статусы перед фильтрацией, чтобы список был актуальным.
        complete_expired_mailings(self.request.user)

        if self.request.user.has_perm("mailings.view_mailing"):
            queryset = Mailing.objects.all()
        else:
            queryset = Mailing.objects.filter(owner=self.request.user)

        return queryset.select_related("message", "owner").prefetch_related(
            "clients"
        )


class MailingDetailView(LoginRequiredMixin, DetailView):
    model = Mailing
    template_name = "mailings/mailing_detail.html"
    context_object_name = "mailing"

    def get_queryset(self):
        # Карточка тоже не должна показывать устаревший статус.
        complete_expired_mailings(self.request.user)

        if self.request.user.has_perm("mailings.view_mailing"):
            queryset = Mailing.objects.all()
        else:
            queryset = Mailing.objects.filter(owner=self.request.user)

        return queryset.select_related("message", "owner").prefetch_related(
            "clients", "attempts__client"
        )


class MailingRefreshStatusesView(LoginRequiredMixin, View):
    """Завершает просроченные рассылки по кнопке."""

    def post(self, request):
        updated = complete_expired_mailings(request.user)

        if updated:
            messages.success(
                request,
                f"Завершено рассылок: {updated}.",
            )
        else:
            messages.info(request, "Просроченных рассылок нет.")

        return redirect("mailings:mailing_list")


class MailingCreateView(LoginRequiredMixin, CreateView):
    model = Mailing
    form_class = MailingForm
    template_name = "mailings/mailing_form.html"
    success_url = reverse_lazy("mailings:mailing_list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.owner = self.request.user
        response = super().form_valid(form)
        clear_home_stats(self.request.user.pk)
        return response


class MailingUpdateView(LoginRequiredMixin, UpdateView):
    model = Mailing
    form_class = MailingForm
    template_name = "mailings/mailing_form.html"
    success_url = reverse_lazy("mailings:mailing_list")

    def get_queryset(self):
        return Mailing.objects.filter(owner=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        clear_home_stats(self.request.user.pk)
        return response


class MailingDeleteView(LoginRequiredMixin, DeleteView):
    model = Mailing
    template_name = "mailings/mailing_confirm_delete.html"
    success_url = reverse_lazy("mailings:mailing_list")

    def get_queryset(self):
        return Mailing.objects.filter(owner=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        clear_home_stats(self.request.user.pk)
        return response


class MailingSendView(LoginRequiredMixin, View):
    """Запускает отправку рассылки по кнопке."""

    def post(self, request, pk):
        mailing = get_object_or_404(
            Mailing,
            pk=pk,
            owner=request.user,
        )
        result = send_mailing(mailing)

        if result["sent"] or result["failed"]:
            messages.success(
                request,
                f"Отправлено: {result['sent']}, ошибок: {result['failed']}.",
            )
        else:
            messages.warning(
                request,
                "Рассылка не отправлена: проверьте статус и период.",
            )

        return redirect("mailings:mailing_detail", pk=mailing.pk)


class MailingDisableView(
    LoginRequiredMixin,
    PermissionRequiredMixin,
    View,
):
    permission_required = "mailings.can_disable_mailing"
    raise_exception = True

    def post(self, request, pk):
        mailing = get_object_or_404(Mailing, pk=pk)

        if mailing.status == Mailing.STATUS_COMPLETED:
            messages.warning(
                request,
                "Завершённую рассылку отключить нельзя.",
            )
        else:
            mailing.status = Mailing.STATUS_DISABLED
            mailing.save(update_fields=["status", "updated_at"])
            clear_home_stats(mailing.owner_id)
            messages.success(request, "Рассылка отключена.")

        return redirect(
            "mailings:mailing_detail",
            pk=mailing.pk,
        )
