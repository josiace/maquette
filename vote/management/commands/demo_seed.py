"""Démo sans Shell : crée les données de test si DEMO_SEED=1.

Utilisé au démarrage sur Render (plan gratuit, pas de Shell disponible) :
mettre la variable d'environnement DEMO_SEED à « 1 » pour obtenir des
étudiants, catégories, votes fictifs et l'admin de démonstration.
Laisser DEMO_SEED vide en production — la commande ne fait alors rien.
"""
import os

from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Lance seed_demo --votes-fictifs uniquement si DEMO_SEED=1 (démo Render)."

    def handle(self, *args, **options):
        if os.environ.get("DEMO_SEED") != "1":
            self.stdout.write("demo_seed : DEMO_SEED non activé, étape ignorée.")
            return
        call_command("seed_demo", votes_fictifs=True, verbosity=0)
        self.stdout.write(
            self.style.SUCCESS(
                "Démo créée (admin / elite-demo-2025 — changez ce compte pour un vrai usage)."
            )
        )
