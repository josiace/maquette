"""
Paramètres du projet « elite » — site de vote de la promotion Élite.
Toute la configuration sensible est lue depuis l'environnement (fichier .env en local).
"""
import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: str = "False") -> bool:
    """Lit une variable d'environnement booléenne ("True"/"1" => True)."""
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


# Clé secrète : obligatoire dès que DEBUG=False (production). Valeur de repli
# non sécurisée uniquement pour le développement local.
DEBUG = env_bool("DEBUG", "True")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-unsecure-key-change-me")
if not DEBUG and SECRET_KEY == "dev-unsecure-key-change-me":
    raise ImproperlyConfigured("SECRET_KEY doit être définie en production.")

# Hôtes autorisés : séparés par des virgules dans l'environnement.
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

# Origines de confiance pour la protection CSRF (ex. https://elite.example.com).
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]

# Sur Render, le nom de domaine externe du service est fourni automatiquement :
# on l'ajoute aux hôtes autorisés et aux origines CSRF (sauf si déjà présent).
RENDER_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_HOSTNAME:
    if RENDER_HOSTNAME not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(RENDER_HOSTNAME)
    origine_render = f"https://{RENDER_HOSTNAME}"
    if origine_render not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origine_render)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "vote.apps.VoteConfig",
]

# URL du site, utilisée dans le message WhatsApp envoyé aux étudiants.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

# Stockage des médias : Cloudinary si CLOUDINARY_URL est définie (production),
# stockage local sinon (développement).
CLOUDINARY_URL = os.environ.get("CLOUDINARY_URL")
if CLOUDINARY_URL:
    CLOUDINARY_STORAGE = {"CLOUDINARY_URL": CLOUDINARY_URL}
    # cloudinary_storage doit venir avant django.contrib.staticfiles.
    INSTALLED_APPS.insert(1, "cloudinary_storage")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # whitenoise sert les fichiers statiques directement (pas de serveur dédié nécessaire).
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "elite.urls"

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

WSGI_APPLICATION = "elite.wsgi.application"

# Base de données : PostgreSQL via DATABASE_URL (Neon en production), SQLite en local sinon.
DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(DATABASE_URL, conn_max_age=600, ssl_require=True)
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Bamako"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": (
            # Cloudinary pour les médias en production, système de fichiers en local.
            "cloudinary_storage.storage.MediaCloudinaryStorage"
            if CLOUDINARY_URL
            else "django.core.files.storage.FileSystemStorage"
        )
    },
    "staticfiles": {
        # En DEBUG, stockage simple pour éviter les erreurs de manifest au premier lancement.
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}
WHITENOISE_USE_FINDERS = DEBUG

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "vote:login"

# --- Sécurité des cookies en production -------------------------------------
# En production, les cookies de session et CSRF sont Secure (HTTPS uniquement)
# et les cookies de session sont HttpOnly (inaccessibles en JavaScript).
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", "True")
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
