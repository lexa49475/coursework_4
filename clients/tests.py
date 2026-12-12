from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from mailings.services import get_home_stats, home_stats_cache_key
from users.models import User

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}


@override_settings(CACHES=LOCMEM_CACHE)
class ClientCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="client-cache@example.com",
            password="password123",
        )
        self.client.force_login(self.user)

    def test_client_create_clears_home_stats_cache(self):
        get_home_stats(self.user)
        cache_key = home_stats_cache_key(self.user.pk)
        self.assertIsNotNone(cache.get(cache_key))

        response = self.client.post(
            reverse("clients:create"),
            {
                "email": "new-client@example.com",
                "full_name": "Новый Клиент",
                "comment": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIsNone(cache.get(cache_key))
