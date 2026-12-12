from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from clients.models import Client


class EmailMessage(models.Model):
    """Шаблон письма для рассылки."""

    subject = models.CharField(max_length=255, verbose_name="Тема письма")
    body = models.TextField(verbose_name="Тело письма")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_messages",
        verbose_name="Владелец",
    )
    created_at = models.DateTimeField(
        auto_now_add=True, verbose_name="Дата создания"
    )
    updated_at = models.DateTimeField(
        auto_now=True, verbose_name="Дата обновления"
    )

    class Meta:
        verbose_name = "сообщение"
        verbose_name_plural = "сообщения"
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject


class Mailing(models.Model):
    """Рассылка сообщения выбранным клиентам."""

    STATUS_CREATED = "created"
    STATUS_STARTED = "started"
    STATUS_COMPLETED = "completed"
    STATUS_DISABLED = "disabled"

    STATUS_CHOICES = [
        (STATUS_CREATED, "Создана"),
        (STATUS_STARTED, "Запущена"),
        (STATUS_COMPLETED, "Завершена"),
        (STATUS_DISABLED, "Отключена"),
    ]

    start_time = models.DateTimeField(
        verbose_name="Дата и время первой отправки",
    )
    end_time = models.DateTimeField(
        verbose_name="Дата и время окончания отправки",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_CREATED,
        verbose_name="Статус",
    )
    message = models.ForeignKey(
        EmailMessage,
        on_delete=models.CASCADE,
        related_name="mailings",
        verbose_name="Сообщение",
    )
    clients = models.ManyToManyField(
        Client,
        related_name="mailings",
        verbose_name="Получатели",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mailings",
        verbose_name="Владелец",
    )
    created_at = models.DateTimeField(
        auto_now_add=True, verbose_name="Дата создания"
    )
    updated_at = models.DateTimeField(
        auto_now=True, verbose_name="Дата обновления"
    )

    class Meta:
        verbose_name = "рассылка"
        verbose_name_plural = "рассылки"
        ordering = ["-created_at"]
        permissions = [
            ("can_disable_mailing", "Может отключать рассылки"),
        ]

    def __str__(self):
        return f"Рассылка #{self.pk}: {self.message.subject}"

    def clean(self):
        # Проверка сработает через формы и админку.
        if (
            self.start_time
            and self.end_time
            and self.start_time >= self.end_time
        ):
            raise ValidationError(
                "Дата окончания должна быть позже даты начала."
            )


class MailingAttempt(models.Model):
    """Одна попытка отправки письма клиенту."""

    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_SUCCESS, "Успешно"),
        (STATUS_FAILED, "Не успешно"),
    ]

    mailing = models.ForeignKey(
        Mailing,
        on_delete=models.CASCADE,
        related_name="attempts",
        verbose_name="Рассылка",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="attempts",
        verbose_name="Клиент",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        verbose_name="Статус",
    )
    server_response = models.TextField(
        blank=True,
        verbose_name="Ответ почтового сервера",
    )
    attempted_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата и время попытки",
    )

    class Meta:
        verbose_name = "попытка рассылки"
        verbose_name_plural = "попытки рассылок"
        ordering = ["-attempted_at"]

    def __str__(self):
        return f"{self.mailing} — {self.client.email} — {self.status}"
