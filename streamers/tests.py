from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework import status

from .models import StreamerProfile


class RegisterTest(TestCase):
    """Тесты регистрации стримера."""

    def setUp(self):
        self.client = APIClient()
        self.url = '/api/auth/register/'

    def test_register_success(self):
        """Регистрация создаёт User + StreamerProfile, возвращает токены."""
        data = {
            'username': 'streamer1',
            'email': 'streamer1@test.com',
            'password': 'testpass123',
            'display_name': 'Cool Streamer',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['username'], 'streamer1')
        self.assertEqual(response.data['display_name'], 'Cool Streamer')
        # Проверяем slug
        self.assertEqual(response.data['slug'], 'streamer1')
        # Проверяем что User и Profile созданы
        self.assertTrue(User.objects.filter(username='streamer1').exists())
        self.assertTrue(StreamerProfile.objects.filter(slug='streamer1').exists())

    def test_register_short_password(self):
        """Пароль < 6 символов → 400."""
        data = {
            'username': 'streamer2',
            'password': '123',
            'display_name': 'Test',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_duplicate_username(self):
        """Дублирующий username → 400."""
        data = {
            'username': 'streamer1',
            'password': 'testpass123',
            'display_name': 'Test',
        }
        self.client.post(self.url, data)
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class JWTAuthTest(TestCase):
    """Тесты JWT-аутентификации."""

    def setUp(self):
        self.client = APIClient()
        # Регистрируем стримера
        self.client.post('/api/auth/register/', {
            'username': 'testuser',
            'password': 'testpass123',
            'display_name': 'Test User',
        })

    def test_token_obtain(self):
        """Получение JWT-токена по логину/паролю."""
        response = self.client.post('/api/auth/token/', {
            'username': 'testuser',
            'password': 'testpass123',
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_token_wrong_password(self):
        """Неверный пароль → 401."""
        response = self.client.post('/api/auth/token/', {
            'username': 'testuser',
            'password': 'wrongpass',
        })
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_without_token(self):
        """Запрос без токена к защищённому endpoint → 401."""
        response = self.client.get('/api/auth/streamers/me/')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ProfileTest(TestCase):
    """Тесты профиля стримера."""

    def setUp(self):
        self.client = APIClient()
        response = self.client.post('/api/auth/register/', {
            'username': 'streamer1',
            'password': 'testpass123',
            'display_name': 'My Stream',
        })
        self.token = response.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.token}')

    def test_get_profile(self):
        """GET /api/auth/streamers/me/ возвращает профиль."""
        response = self.client.get('/api/auth/streamers/me/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['display_name'], 'My Stream')
        self.assertEqual(response.data['slug'], 'streamer1')
        self.assertIn('donation_url', response.data)

    def test_update_profile(self):
        """PATCH /api/auth/streamers/me/ обновляет профиль."""
        response = self.client.patch('/api/auth/streamers/me/', {
            'display_name': 'Updated Name',
            'min_donation_amount': '50.00',
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['display_name'], 'Updated Name')
        self.assertEqual(response.data['min_donation_amount'], '50.00')

    def test_public_profile(self):
        """GET /api/auth/streamers/<slug>/public/ — публичная инфо."""
        self.client.credentials()  # Убираем токен
        response = self.client.get('/api/auth/streamers/streamer1/public/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['display_name'], 'My Stream')
        self.assertNotIn('telegram_chat_id', response.data)
