from django import forms

from clients.models import Client

from .models import EmailMessage, Mailing


class EmailMessageForm(forms.ModelForm):
    class Meta:
        model = EmailMessage
        fields = ('subject', 'body')
        widgets = {
            'subject': forms.TextInput(attrs={'class': 'form-control'}),
            'body': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 6}
            ),
        }


class MailingForm(forms.ModelForm):
    # datetime-local отправляет дату в формате с буквой T.
    start_time = forms.DateTimeField(
        label='Дата и время первой отправки',
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M',
            attrs={'class': 'form-control', 'type': 'datetime-local'},
        ),
    )
    end_time = forms.DateTimeField(
        label='Дата и время окончания отправки',
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M',
            attrs={'class': 'form-control', 'type': 'datetime-local'},
        ),
    )

    class Meta:
        model = Mailing
        fields = ('start_time', 'end_time', 'message', 'clients')
        widgets = {
            'message': forms.Select(attrs={'class': 'form-select'}),
            'clients': forms.CheckboxSelectMultiple(
                attrs={'class': 'form-check-input'}
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        # Пользователь может выбрать только свои сообщения и клиентов.
        if user is not None:
            self.fields['message'].queryset = EmailMessage.objects.filter(
                owner=user
            )
            self.fields['clients'].queryset = Client.objects.filter(
                owner=user
            )
