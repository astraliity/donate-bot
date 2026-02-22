from django.contrib import admin
from django.shortcuts import get_object_or_404, render
from django.urls import path, include
from django.views.generic import TemplateView
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from streamers.models import StreamerProfile


def donate_page(request, slug):
    """Страница доната — публичная, по slug стримера."""
    streamer = get_object_or_404(StreamerProfile, slug=slug, is_active=True)
    return render(request, 'donations/donate_page.html', {'streamer': streamer})


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/token/', TokenObtainPairView.as_view(), name='token_obtain'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/auth/', include('streamers.urls')),
    path('api/', include('donations.urls')),
    # Страница доната
    path('donate/<slug:slug>/', donate_page, name='donate_page'),
    # OBS overlay
    path(
        'overlay/<slug:slug>/',
        TemplateView.as_view(template_name='overlay/overlay.html'),
        name='overlay',
    ),
]
