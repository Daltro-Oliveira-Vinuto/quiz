# backend/accounts/views.py
"""
Login do quiz.

Duas formas de entrar, as duas para qualquer usuário cadastrado:

1. Usuário (ou email) + senha  ->  POST /api/auth/login/
2. Conta Google                 ->  GET  /api/auth/google/

Os usuários são os do próprio Django (django.contrib.auth.models.User):
quem cadastra é o admin, pelo painel /admin/ (ou com createsuperuser).
No login com Google, o email da conta Google precisa ser o mesmo email
cadastrado no usuário. Com GOOGLE_AUTO_CREATE_USERS=True, quem ainda não
tem cadastro é criado automaticamente como usuário comum (sem admin).

As duas formas devolvem o mesmo par de tokens JWT (access + refresh).
"""
import secrets
import urllib.parse

import requests as http_requests
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.shortcuts import redirect
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import LoginSerializer, UserSerializer

User = get_user_model()

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
STATE_COOKIE = "google_oauth_state"


class LoginRateThrottle(AnonRateThrottle):
    """Limita tentativas de senha por IP (configurado em settings: 'login')."""
    scope = "login"


def tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    refresh["username"] = user.username
    refresh["is_staff"] = user.is_staff
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


# ------------------------------------------------------------------
# Usuário + senha
# ------------------------------------------------------------------

@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def login_view(request):
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    identifier = serializer.validated_data["username"].strip()
    password = serializer.validated_data["password"]

    # Aceita o email no lugar do usuário
    username = identifier
    if "@" in identifier:
        match = User.objects.filter(email__iexact=identifier).first()
        if match:
            username = match.get_username()

    user = authenticate(request, username=username, password=password)
    if user is None:
        # authenticate() devolve None também para usuário inativo
        return Response(
            {"detail": "Usuário ou senha incorretos."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    return Response({"user": UserSerializer(user).data, **tokens_for_user(user)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    return Response(UserSerializer(request.user).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def auth_config(request):
    """O frontend usa para saber se mostra o botão do Google."""
    return Response({
        "google_enabled": bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
        "login_required": settings.QUIZ_REQUIRE_LOGIN,
    })


# ------------------------------------------------------------------
# Google OAuth 2.0 (fluxo "authorization code", feito no backend)
# ------------------------------------------------------------------

def _frontend_redirect(**params):
    """
    Volta para o frontend com o resultado no fragmento (#...).
    O fragmento não é enviado a servidores nem fica em logs de acesso,
    por isso os tokens vão nele e não na query string.
    """
    fragment = urllib.parse.urlencode(params)
    return redirect(f"{settings.FRONTEND_URL.rstrip('/')}/#{fragment}")


def _error(message):
    response = _frontend_redirect(auth_error=message)
    response.delete_cookie(STATE_COOKIE)
    return response


@api_view(["GET"])
@permission_classes([AllowAny])
def google_login(request):
    if not (settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET):
        return _error("Login com Google não está configurado no servidor.")

    # "state" aleatório guardado num cookie: no retorno o Google devolve o
    # mesmo valor, o que prova que o login começou neste navegador (CSRF).
    state = secrets.token_urlsafe(32)
    params = urllib.parse.urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })
    response = redirect(f"{GOOGLE_AUTH_URL}?{params}")
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
    )
    return response


@api_view(["GET"])
@permission_classes([AllowAny])
def google_callback(request):
    if request.query_params.get("error"):
        return _error("Login com Google cancelado.")

    code = request.query_params.get("code")
    state = request.query_params.get("state")
    expected_state = request.COOKIES.get(STATE_COOKIE)
    if not code or not state or not expected_state or not secrets.compare_digest(state, expected_state):
        return _error("Sessão de login expirada. Tente de novo.")

    try:
        token_resp = http_requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            return _error("O Google recusou o login.")

        info = http_requests.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        ).json()
    except (http_requests.RequestException, ValueError):
        return _error("Não foi possível falar com o Google. Tente de novo.")

    email = (info.get("email") or "").strip()
    if not email or not info.get("email_verified"):
        return _error("A conta Google não tem email verificado.")

    user = User.objects.filter(email__iexact=email).order_by("id").first()

    if user is None:
        if not settings.GOOGLE_AUTO_CREATE_USERS:
            return _error(f"O email {email} não está cadastrado. Peça ao administrador para cadastrá-lo.")
        user = User.objects.create_user(
            username=_free_username(email),
            email=email,
            first_name=(info.get("given_name") or "")[:150],
            last_name=(info.get("family_name") or "")[:150],
        )
        user.set_unusable_password()
        user.save()

    if not user.is_active:
        return _error("Esta conta está desativada.")

    tokens = tokens_for_user(user)
    response = _frontend_redirect(access=tokens["access"], refresh=tokens["refresh"])
    response.delete_cookie(STATE_COOKIE)
    return response


def _free_username(email):
    base = email.split("@")[0][:140] or "usuario"
    candidate, n = base, 1
    while User.objects.filter(username=candidate).exists():
        n += 1
        candidate = f"{base}{n}"
    return candidate
