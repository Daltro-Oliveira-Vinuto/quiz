"""
Testes do login:  python manage.py test accounts
"""
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from quiz.models import Choice, Question, Quiz, QuizSession

User = get_user_model()


class PasswordLoginTests(TestCase):
    def setUp(self):
        cache.clear()  # zera o limite de tentativas entre os testes
        self.client = APIClient()
        self.user = User.objects.create_user(
            "maria", email="Maria@Exemplo.com", password="senha-forte-123",
            first_name="Maria", last_name="Souza",
        )

    def test_login_with_username(self):
        r = self.client.post("/api/auth/login/", {"username": "maria", "password": "senha-forte-123"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)
        self.assertEqual(r.data["user"]["display_name"], "Maria Souza")
        self.assertFalse(r.data["user"]["is_staff"])

    def test_login_with_email_case_insensitive(self):
        r = self.client.post("/api/auth/login/", {"username": "maria@exemplo.com", "password": "senha-forte-123"})
        self.assertEqual(r.status_code, 200)

    def test_wrong_password(self):
        r = self.client.post("/api/auth/login/", {"username": "maria", "password": "errada"})
        self.assertEqual(r.status_code, 401)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        r = self.client.post("/api/auth/login/", {"username": "maria", "password": "senha-forte-123"})
        self.assertEqual(r.status_code, 401)

    def test_me_and_refresh(self):
        tokens = self.client.post(
            "/api/auth/login/", {"username": "maria", "password": "senha-forte-123"}
        ).data
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        r = self.client.get("/api/auth/me/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["username"], "maria")

        self.client.credentials()
        r = self.client.post("/api/auth/refresh/", {"refresh": tokens["refresh"]})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)

    def test_login_is_rate_limited(self):
        for _ in range(10):
            self.client.post("/api/auth/login/", {"username": "maria", "password": "x"})
        r = self.client.post("/api/auth/login/", {"username": "maria", "password": "senha-forte-123"})
        self.assertEqual(r.status_code, 429)


def _fake_google(email, verified=True):
    """Simula as respostas do Google (token e userinfo)."""
    token = mock.Mock()
    token.json.return_value = {"access_token": "tok"}
    info = mock.Mock()
    info.json.return_value = {
        "email": email, "email_verified": verified,
        "given_name": "Ana", "family_name": "Lima",
    }
    return token, info


@override_settings(
    GOOGLE_CLIENT_ID="cid",
    GOOGLE_CLIENT_SECRET="secret",
    GOOGLE_REDIRECT_URI="http://testserver/api/auth/google/callback/",
    FRONTEND_URL="http://front.test",
)
class GoogleLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def start(self):
        r = self.client.get("/api/auth/google/")
        self.assertEqual(r.status_code, 302)
        url = urlparse(r["Location"])
        self.assertEqual(url.netloc, "accounts.google.com")
        return parse_qs(url.query)["state"][0]

    def callback(self, state, email, verified=True):
        token, info = _fake_google(email, verified)
        with mock.patch("accounts.views.http_requests.post", return_value=token), \
             mock.patch("accounts.views.http_requests.get", return_value=info):
            r = self.client.get("/api/auth/google/callback/", {"code": "abc", "state": state})
        self.assertEqual(r.status_code, 302)
        location = urlparse(r["Location"])
        self.assertEqual(f"{location.scheme}://{location.netloc}", "http://front.test")
        return parse_qs(location.fragment)

    def test_registered_user_logs_in(self):
        User.objects.create_user("ana", email="ana@gmail.com", password="x")
        result = self.callback(self.start(), "Ana@gmail.com")
        self.assertIn("access", result)
        self.assertIn("refresh", result)

    def test_unregistered_user_is_refused(self):
        result = self.callback(self.start(), "novo@gmail.com")
        self.assertIn("auth_error", result)
        self.assertFalse(User.objects.filter(email="novo@gmail.com").exists())

    @override_settings(GOOGLE_AUTO_CREATE_USERS=True)
    def test_auto_create_users(self):
        User.objects.create_user("novo", email="outro@x.com", password="x")
        result = self.callback(self.start(), "novo@gmail.com")
        self.assertIn("access", result)
        user = User.objects.get(email="novo@gmail.com")
        self.assertEqual(user.username, "novo2")  # "novo" já existia
        self.assertFalse(user.is_staff)
        self.assertFalse(user.has_usable_password())

    def test_unverified_email_is_refused(self):
        User.objects.create_user("ana", email="ana@gmail.com", password="x")
        result = self.callback(self.start(), "ana@gmail.com", verified=False)
        self.assertIn("auth_error", result)

    def test_wrong_state_is_refused(self):
        User.objects.create_user("ana", email="ana@gmail.com", password="x")
        self.start()
        result = self.callback("estado-forjado", "ana@gmail.com")
        self.assertIn("auth_error", result)

    def test_config_endpoint(self):
        r = self.client.get("/api/auth/config/")
        self.assertEqual(r.data, {"google_enabled": True, "login_required": False})

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_google_disabled(self):
        r = self.client.get("/api/auth/google/")
        self.assertIn("auth_error", r["Location"])


class LoggedPlayerTests(TestCase):
    """Integração do login com as sessões do quiz."""

    @classmethod
    def setUpTestData(cls):
        cls.quiz = Quiz.objects.create(title="Q", questions_per_session=1)
        q = Question.objects.create(quiz=cls.quiz, text="P?")
        Choice.objects.create(question=q, text="A", is_correct=True)
        Choice.objects.create(question=q, text="B")
        cls.user = User.objects.create_user("joao", password="senha-forte-123", first_name="João")

    def setUp(self):
        self.client = APIClient()

    def login(self, client=None):
        client = client or self.client
        cache.clear()
        tokens = client.post(
            "/api/auth/login/", {"username": "joao", "password": "senha-forte-123"}
        ).data
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    def test_logged_session_uses_registered_name(self):
        self.login()
        r = self.client.post("/api/quiz/session/", {"quiz": self.quiz.id, "player_name": ""}, format="json")
        self.assertEqual(r.status_code, 201)
        session = QuizSession.objects.get(pk=r.data["id"])
        self.assertEqual(session.user, self.user)
        self.assertEqual(session.player_name, "João")

    def test_typed_name_is_kept(self):
        self.login()
        r = self.client.post("/api/quiz/session/", {"quiz": self.quiz.id, "player_name": "Jota"}, format="json")
        self.assertEqual(QuizSession.objects.get(pk=r.data["id"]).player_name, "Jota")

    def test_other_people_cannot_finish_my_session(self):
        self.login()
        sid = self.client.post("/api/quiz/session/", {"quiz": self.quiz.id}, format="json").data["id"]
        anon = APIClient()
        r = anon.patch(f"/api/quiz/session/{sid}/finish/", {"score": 1, "total_questions": 1}, format="json")
        self.assertEqual(r.status_code, 404)
        r = self.client.patch(f"/api/quiz/session/{sid}/finish/", {"score": 1, "total_questions": 1}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_anonymous_play_still_works_by_default(self):
        r = self.client.get(f"/api/quizzes/{self.quiz.id}/")
        self.assertEqual(r.status_code, 200)

    @override_settings(QUIZ_REQUIRE_LOGIN=True)
    def test_require_login(self):
        self.assertEqual(self.client.get("/api/quizzes/").status_code, 200)  # lista continua pública
        self.assertEqual(self.client.get("/api/ranking/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/quizzes/{self.quiz.id}/").status_code, 401)
        self.login()
        self.assertEqual(self.client.get(f"/api/quizzes/{self.quiz.id}/").status_code, 200)
