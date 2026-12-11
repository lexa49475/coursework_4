from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('users.urls')),
    path('clients/', include('clients.urls')),
    path('', include('mailings.urls')),
    path('', TemplateView.as_view(template_name='home.html'), name='home'),
]
