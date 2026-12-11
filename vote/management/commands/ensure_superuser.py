"""Crée l'administrateur de production depuis l'environnement (idempotent).

Utilisé au démarrage sur Render (pas de Shell disponible en plan gratuit) :
lire DJANGO_SUPERUSER_USERNAME, DJANGO_SUPERUSER_EMAIL et
DJANGO_SUPERUSER_PASSWORD depuis les variables d'environnement du service.
Si l'administrateur existe déjà, rien n'est modifié (le mot de passe ne
sera jamais écrasé ni affiché).
"""
import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Crée le superuser depuis DJANGO_SUPERUSER_USERNAME/EMAIL/PASSWORD "
        "s'il n'existe pas encore. Sans effet si les variables sont absentes "
        "ou si le compte existe déjà."
    )

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        if not username or not password:
            self.stdout.write(
                "ensure_superuser : variables DJANGO_SUPERUSER_* absentes, "
                "étape ignorée."
            )
            return
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"ensure_superuser : « {username} » existe déjà.")
            return
        User.objects.create_superuser(username, email, password)
        self.stdout.write(self.style.SUCCESS(f"Superuser « {username} » créé."))
