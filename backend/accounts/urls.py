from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    path("config/", views.auth_config, name="auth-config"),
    path("login/", views.login_view, name="auth-login"),
    path("refresh/", TokenRefreshView.as_view(), name="auth-refresh"),
    path("me/", views.me, name="auth-me"),
    path("google/", views.google_login, name="auth-google"),
    path("google/callback/", views.google_callback, name="auth-google-callback"),
]
