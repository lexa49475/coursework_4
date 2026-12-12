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
    TemplateView,
    UpdateView,
)
from django.db.models import Count, Q

from .forms import EmailMessageForm, MailingForm
from .models import EmailMessage, Mailing, MailingAttempt
from .services import send_mailing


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
        if self.request.user.has_perm("mailings.view_mailing"):
            queryset = Mailing.objects.all()
        else:
            queryset = Mailing.objects.filter(owner=self.request.user)

        return queryset.select_related("message", "owner").prefetch_related(
            "clients", "attempts__client"
        )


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
        return super().form_valid(form)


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


class MailingDeleteView(LoginRequiredMixin, DeleteView):
    model = Mailing
    template_name = "mailings/mailing_confirm_delete.html"
    success_url = reverse_lazy("mailings:mailing_list")

    def get_queryset(self):
        return Mailing.objects.filter(owner=self.request.user)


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
            messages.success(request, "Рассылка отключена.")

        return redirect(
            "mailings:mailing_detail",
            pk=mailing.pk,
        )


class StatisticsView(LoginRequiredMixin, TemplateView):
    """Сводка по попыткам отправки текущего пользователя."""

    template_name = "mailings/statistics.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        attempts = MailingAttempt.objects.filter(
            mailing__owner=self.request.user
        )

        totals = attempts.aggregate(
            total=Count("id"),
            successful=Count(
                "id",
                filter=Q(status=MailingAttempt.STATUS_SUCCESS),
            ),
            failed=Count(
                "id",
                filter=Q(status=MailingAttempt.STATUS_FAILED),
            ),
        )

        mailings = (
            Mailing.objects
            .filter(owner=self.request.user)
            .select_related("message")
            .annotate(
                total_attempts=Count("attempts"),
                successful_attempts=Count(
                    "attempts",
                    filter=Q(
                        attempts__status=MailingAttempt.STATUS_SUCCESS
                    ),
                ),
                failed_attempts=Count(
                    "attempts",
                    filter=Q(
                        attempts__status=MailingAttempt.STATUS_FAILED
                    ),
                ),
            )
            .order_by("-created_at")
        )

        context.update({
            "total_attempts": totals["total"],
            "successful_attempts": totals["successful"],
            "failed_attempts": totals["failed"],
            "mailings": mailings,
        })
        return context
