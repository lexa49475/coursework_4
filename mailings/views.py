from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from .forms import EmailMessageForm
from .models import EmailMessage


class MessageListView(LoginRequiredMixin, ListView):
    model = EmailMessage
    template_name = 'mailings/message_list.html'
    context_object_name = 'email_messages'

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageDetailView(LoginRequiredMixin, DetailView):
    model = EmailMessage
    template_name = 'mailings/message_detail.html'
    context_object_name = 'email_message'

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageCreateView(LoginRequiredMixin, CreateView):
    model = EmailMessage
    form_class = EmailMessageForm
    template_name = 'mailings/message_form.html'
    success_url = reverse_lazy('mailings:message_list')

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)


class MessageUpdateView(LoginRequiredMixin, UpdateView):
    model = EmailMessage
    form_class = EmailMessageForm
    template_name = 'mailings/message_form.html'
    success_url = reverse_lazy('mailings:message_list')

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)


class MessageDeleteView(LoginRequiredMixin, DeleteView):
    model = EmailMessage
    template_name = 'mailings/message_confirm_delete.html'
    success_url = reverse_lazy('mailings:message_list')

    def get_queryset(self):
        return EmailMessage.objects.filter(owner=self.request.user)
