"""Configuration de l'application de vote."""
from django.apps import AppConfig


class VoteConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "vote"
    verbose_name = "Vote Élite"
