import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView

from .forms import EmailLoginForm, RegisterForm
from .models import User


class RegisterView(CreateView):
    """Регистрация с подтверждением email."""

    model = User
    form_class = RegisterForm
    template_name = "users/register.html"
    success_url = reverse_lazy("email_verification_sent")

    def form_valid(self, form):
        user = form.save(commit=False)
        user.is_active = False
        user.email_verification_token = secrets.token_urlsafe(32)
        user.save()

        verify_url = self.request.build_absolute_uri(
            reverse("verify_email", args=[user.email_verification_token])
        )
        send_mail(
            subject="Подтверждение email — MyMailingService",
            message=(
                "Вы регистрируетесь в MyMailingService.\n\n"
                f"Перейдите по ссылке: {verify_url}"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
        messages.success(
            self.request,
            "Регистрация завершена. Проверьте почту и подтвердите email.",
        )
        return redirect(self.success_url)


class EmailVerificationSentView(TemplateView):
    template_name = "users/email_verification_sent.html"


class VerifyEmailView(View):
    """Активация пользователя по токену из письма."""

    def get(self, request, token):
        user = User.objects.filter(email_verification_token=token).first()

        if not user:
            messages.error(request, "Ссылка подтверждения недействительна.")
            return redirect("login")

        user.is_active = True
        user.is_email_verified = True
        user.email_verification_token = ""
        user.save(
            update_fields=[
                "is_active",
                "is_email_verified",
                "email_verification_token",
            ]
        )
        messages.success(request, "Email подтверждён. Теперь можно войти.")
        return redirect("login")


class EmailLoginView(LoginView):
    template_name = "users/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True


class ManagerUserListView(
    LoginRequiredMixin,
    UserPassesTestMixin,
    ListView,
):
    model = User
    template_name = "users/user_list.html"
    context_object_name = "users"
    raise_exception = True

    def test_func(self):
        return self.request.user.has_perm("users.can_block_user")

    def get_queryset(self):
        return User.objects.order_by("email")


class ManagerUserToggleView(
    LoginRequiredMixin,
    UserPassesTestMixin,
    View,
):
    raise_exception = True

    def test_func(self):
        return self.request.user.has_perm("users.can_block_user")

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)

        if target == request.user:
            messages.warning(request, "Нельзя заблокировать себя.")
        elif target.is_superuser:
            messages.warning(
                request,
                "Нельзя заблокировать суперпользователя.",
            )
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            messages.success(
                request,
                "Пользователь разблокирован."
                if target.is_active
                else "Пользователь заблокирован.",
            )

        return redirect("manager_user_list")
