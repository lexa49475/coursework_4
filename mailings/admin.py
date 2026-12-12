from django.contrib import admin

from .models import EmailMessage, Mailing, MailingAttempt


@admin.register(EmailMessage)
class EmailMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'owner', 'created_at')
    search_fields = ('subject', 'body')


@admin.register(Mailing)
class MailingAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'message',
        'owner',
        'status',
        'start_time',
        'end_time',
    )
    list_filter = ('status',)
    search_fields = ('message__subject', 'owner__email')
    filter_horizontal = ('clients',)


@admin.register(MailingAttempt)
class MailingAttemptAdmin(admin.ModelAdmin):
    list_display = (
        'mailing',
        'client',
        'status',
        'attempted_at',
    )
    list_filter = ('status',)
    search_fields = ('client__email', 'mailing__message__subject')
