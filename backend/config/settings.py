# backend/config/settings.py

from pathlib import Path
from datetime import timedelta
import environ
import os
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# ==========================================================
# BASE CONFIG
# ==========================================================

DEBUG = env.bool("DEBUG", default=False)
SECRET_KEY = env("SECRET_KEY")

ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1"]
)

FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173")

# ==========================================================
# CLOUDINARY
# ==========================================================

CLOUDINARY_URL = env("CLOUDINARY_URL", default=None)

if CLOUDINARY_URL:
    import cloudinary
    cloudinary.config(cloudinary_url=CLOUDINARY_URL, secure=True)

# ==========================================================
# STORAGE
# ==========================================================

if DEBUG:
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

    MEDIA_URL = "/media/"
    MEDIA_ROOT = os.path.join(BASE_DIR, "media")

else:
    STORAGES = {
        "default": {
            "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

    MEDIA_URL = "/media/"

# ==========================================================
# SECURITY (PRODUCTION)
# ==========================================================

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"

    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True

# ==========================================================
# APPLICATIONS
# ==========================================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "rest_framework_nested",
    "cloudinary",
    "cloudinary_storage",

    # local apps
    'quiz',
    'api',
    'accounts',   # login (usuário/senha e Google)
    'importer',   # importação de quizzes por planilha

    
]

# ==========================================================
# MIDDLEWARE
# ==========================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "corsheaders.middleware.CorsMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",

    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# ==========================================================
# URLS / ASGI / WSGI
# ==========================================================

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ==========================================================
# TEMPLATES
# ==========================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ==========================================================
# DATABASE
# ==========================================================
# Banco escolhido pela variável DB_ENGINE do .env:
#   DB_ENGINE=mysql     -> MySQL 8 (padrão)
#   DB_ENGINE=mariadb   -> MariaDB (mesmo backend do MySQL)
#   DB_ENGINE=postgres  -> PostgreSQL (driver psycopg já instalado)
#
# Conexão por uma das duas formas:
#   1) DATABASE_URL=mysql://usuario:senha@host:3306/nome
#      (ou postgresql://... quando DB_ENGINE=postgres)
#   2) DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT
#
# O schema e as queries usam só o ORM do Django, sem SQL específico de
# um banco, então as mesmas migrations servem para os dois.
from django.core.exceptions import ImproperlyConfigured

DB_ENGINE = env("DB_ENGINE", default="mysql").strip().lower()

DB_BACKENDS = {
    "mysql": ("django.db.backends.mysql", "3306"),
    "postgres": ("django.db.backends.postgresql", "5432"),
    # TiDB Cloud (compatível com MySQL; plano Starter gratuito).
    # Usa o backend django-tidb, que corrige as diferenças em relação ao MySQL.
    "tidb": ("django_tidb", "4000"),
}

if DB_ENGINE == "postgresql":
    DB_ENGINE = "postgres"
elif DB_ENGINE == "mariadb":
    # MariaDB usa o mesmo backend do MySQL no Django
    DB_ENGINE = "mysql"

if DB_ENGINE not in DB_BACKENDS:
    raise ImproperlyConfigured(
        f"DB_ENGINE inválido: '{DB_ENGINE}'. Use 'mysql' (padrão), 'tidb' ou 'postgres'."
    )

DB_BACKEND, DB_DEFAULT_PORT = DB_BACKENDS[DB_ENGINE]

DATABASE_URL = env("DATABASE_URL", default=None)

# Segundos que uma conexão fica aberta para reaproveitar. Use 0 em bancos
# gratuitos com poucas conexões simultâneas (ex.: Clever Cloud DEV, limite 5).
DB_CONN_MAX_AGE = env.int("DB_CONN_MAX_AGE", default=600)

if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(DATABASE_URL, conn_max_age=DB_CONN_MAX_AGE),
    }
    if DB_ENGINE == "tidb" and DATABASES["default"]["ENGINE"] == "django.db.backends.mysql":
        # a URL do TiDB é mysql://..., só o backend do Django muda
        DATABASES["default"]["ENGINE"] = DB_BACKEND
    if DATABASES["default"]["ENGINE"] != DB_BACKEND:
        raise ImproperlyConfigured(
            f"DATABASE_URL não é de {DB_ENGINE}, mas DB_ENGINE={DB_ENGINE}. "
            "Ajuste o DB_ENGINE ou a URL no .env."
        )
else:
    DATABASES = {
        "default": {
            "ENGINE": DB_BACKEND,
            "NAME": env("DB_NAME"),
            "USER": env("DB_USER"),
            "PASSWORD": env("DB_PASSWORD"),
            "HOST": env("DB_HOST", default="127.0.0.1"),
            "PORT": env("DB_PORT", default=DB_DEFAULT_PORT),
            "CONN_MAX_AGE": DB_CONN_MAX_AGE,
        }
    }

if DB_ENGINE in ("mysql", "tidb"):
    # - utf8mb4: Unicode completo (acentos e emojis)
    # - STRICT_TRANS_TABLES: erro em vez de truncar/converter dados
    # - READ COMMITTED: mesmo isolamento padrão do PostgreSQL
    DATABASES["default"].setdefault("OPTIONS", {}).update({
        "charset": "utf8mb4",
        "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        "isolation_level": "read committed",
    })
    # banco de testes criado já em utf8mb4
    DATABASES["default"]["TEST"] = {
        "CHARSET": "utf8mb4",
        "COLLATION": "utf8mb4_unicode_ci",
    }

    # Conexão criptografada (TLS). O TiDB Cloud exige; outros provedores
    # MySQL na nuvem costumam exigir também. Localmente fica desligado.
    #   DB_SSL=True           liga o TLS (padrão: True no tidb, False no mysql)
    #   DB_SSL_CA=/caminho    certificado da autoridade; o padrão é o do
    #                         sistema (Render, Docker e Ubuntu/Debian têm)
    #   DB_SSL_MODE           VERIFY_IDENTITY (padrão, confere o certificado
    #                         e o nome do host) ou REQUIRED (só criptografa)
    # Sem o ssl_mode o driver aceita cair para conexão sem criptografia.
    if env.bool("DB_SSL", default=(DB_ENGINE == "tidb")):
        DATABASES["default"]["OPTIONS"]["ssl"] = {
            "ca": env("DB_SSL_CA", default="/etc/ssl/certs/ca-certificates.crt"),
        }
        DATABASES["default"]["OPTIONS"]["ssl_mode"] = env(
            "DB_SSL_MODE", default="VERIFY_IDENTITY"
        )


# ==========================================================
# INTERNATIONALIZATION
# ==========================================================

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"

USE_I18N = True
USE_TZ = True

# ==========================================================
# STATIC
# ==========================================================

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ==========================================================
# CORS / CSRF
# ==========================================================

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173"]
)

CSRF_TRUSTED_ORIGINS = env.list(
    "CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:5173"]
)

CORS_ALLOW_CREDENTIALS = True

# ==========================================================
# DRF
# ==========================================================

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 10,
    "DEFAULT_FILTER_BACKENDS": [
        "rest_framework.filters.OrderingFilter",
    ],
    # limite de tentativas de login por IP (contra força bruta)
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
    },
}

# ==========================================================
# JWT
# ==========================================================

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}


# ==========================================================
# AUTH
# ==========================================================
"""
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
"""

# ==========================================================
# GOOGLE AUTH
# ==========================================================

GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="")

GOOGLE_REDIRECT_URI = env(
    "GOOGLE_REDIRECT_URI",
    default="http://localhost:8000/api/auth/google/callback/"
)


# Sem cadastro prévio, o login com Google é recusado (padrão).
# Com True, quem entra pelo Google pela primeira vez vira usuário comum.
GOOGLE_AUTO_CREATE_USERS = env.bool("GOOGLE_AUTO_CREATE_USERS", default=False)

# ==========================================================
# QUIZ
# ==========================================================

# False (padrão): qualquer pessoa joga; quem estiver logado joga com o
# próprio nome. True: só usuários logados abrem e jogam os quizzes
# (a lista de quizzes e o ranking continuam públicos).
QUIZ_REQUIRE_LOGIN = env.bool("QUIZ_REQUIRE_LOGIN", default=False)

# ==========================================================
# REDIS / CHANNELS
# ==========================================================

REDIS_URL = env("REDIS_URL", default="redis://127.0.0.1:6379")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [(REDIS_URL)],
        },
    },
}