"""Commande de démonstration : étudiants, catégories, nominés, admin, votes."""
import random

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from vote.models import Category, EventSettings, Nominee, Student
from vote.services import enregistrer_vote, normaliser_telephone

# 20 étudiants fictifs avec des numéros malien plausibles.
ETUDIANTS = [
    "Aminata Traoré", "Boubacar Sidibé", "Fatoumata Diallo", "Ibrahim Keïta",
    "Mariam Coulibaly", "Moussa Diarra", "Oumou Sangaré", "Sékou Camara",
    "Aïssata Bah", "Cheick Konaté", "Djeneba Sissoko", "Hamidou Fofana",
    "Kadiatou Touré", "Lassana Cissé", "Nana Aïcha Maïga", "Oumar Dembélé",
    "Rokia Sanogo", "Souleymane Kanté", "Tenin Djetou", "Yacouba Doumbia",
]

# 3 catégories de prix avec 4 nominés chacune, puis 1 sondage.
PRIX = [
    ("Étudiant·e de l'année", "Récompense l'étudiant·e le plus brillant de la promotion."),
    ("Meilleur·elle esprit d'équipe", "Récompense la personne la plus solidaire."),
    ("Prix de la créativité", "Récompense l'idée la plus originale de l'année."),
]
SONDAGE = ("Thème du gala", "Sondage : quel thème pour la soirée de gala ?")
NOMINES_SONDAGE = ["Bal masqué", "Années 2000", "Soirée blanche", "Afro-chic"]

# Identifiants de l'administrateur de démonstration (tests uniquement).
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "elite-demo-2025"


class Command(BaseCommand):
    help = (
        "Données de démonstration : 20 étudiants, 3 prix, 1 sondage, "
        "superuser admin (elite-demo-2025). Avec --votes-fictifs : ouvre les "
        "catégories, simule les votes et révèle 2 prix pour tester l'écran gala."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--votes-fictifs",
            action="store_true",
            help="Ouvre les catégories, simule des votes et révèle des résultats.",
        )

    def handle(self, *args, **options):
        # Étudiants : numéros 70000000 à 70000019.
        for index, nom in enumerate(ETUDIANTS):
            Student.objects.get_or_create(
                phone=normaliser_telephone(f"700000{index:02d}"),
                defaults={"full_name": nom},
            )

        categories_prix = []
        position_categorie = 1
        for titre, description in PRIX:
            categorie, _ = Category.objects.get_or_create(
                title=titre,
                defaults={
                    "description": description,
                    "kind": "award",
                    "status": "draft",
                    "position": position_categorie,
                },
            )
            categories_prix.append(categorie)
            for index, nom in enumerate(
                [s.full_name for s in Student.objects.all()[:4]], start=1
            ):
                Nominee.objects.get_or_create(
                    category=categorie, name=nom, defaults={"position": index}
                )
            position_categorie += 1

        sondage, _ = Category.objects.get_or_create(
            title=SONDAGE[0],
            defaults={
                "description": SONDAGE[1],
                "kind": "poll",
                "status": "draft",
                "position": position_categorie,
                "show_live_results": True,
            },
        )
        for index, nom in enumerate(NOMINES_SONDAGE, start=1):
            Nominee.objects.get_or_create(
                category=sondage, name=nom, defaults={"position": index}
            )

        # Administrateur de démonstration (uniquement s'il n'existe aucun superuser).
        if not User.objects.filter(is_superuser=True).exists():
            User.objects.create_superuser(ADMIN_USERNAME, "admin@example.com", ADMIN_PASSWORD)
            self.stdout.write(
                self.style.WARNING(
                    f"Superuser de démo créé : {ADMIN_USERNAME} / {ADMIN_PASSWORD} "
                    "(changez le mot de passe en production !)"
                )
            )

        if options["votes_fictifs"]:
            self._simuler_votes(categories_prix, sondage)

        self.stdout.write(
            self.style.SUCCESS(
                f"Démo prête : {Student.objects.count()} étudiants, "
                f"{Category.objects.count()} catégories."
            )
        )
        if options["votes_fictifs"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "Écran gala : connectez-vous avec le superuser puis ouvrez /gala/."
                )
            )

    def _simuler_votes(self, categories_prix, sondage):
        """Ouvre les catégories, fait voter les 20 étudiants, révèle 2 prix."""
        etudiants = list(Student.objects.all())
        for index, categorie in enumerate(categories_prix):
            categorie.status = "open"
            categorie.save(update_fields=["status"])
            for etudiant in etudiants:
                if random.random() < 0.15:
                    continue  # chaque étudiant peut s'abstenir
                nominé = random.choice(list(categorie.nominees.all()))
                try:
                    enregistrer_vote(etudiant, categorie, nominé)
                except Exception:
                    continue
            # Les 2 premiers prix sont révélés, le dernier reste simplement fermé.
            categorie.status = "revealed" if index < 2 else "closed"
            categorie.save(update_fields=["status"])

        # Le sondage reste ouvert avec résultats en direct (démo d'un vote en cours).
        sondage.status = "open"
        sondage.save(update_fields=["status"])
        for etudiant in etudiants:
            if random.random() < 0.3:
                continue
            option = random.choice(list(sondage.nominees.all()))
            try:
                enregistrer_vote(etudiant, sondage, option)
            except Exception:
                continue

        # Clôture du vote dans 2 heures (le compte à rebours de l'accueil tourne).
        reglages = EventSettings.charger()
        reglages.voting_closes_at = timezone.now() + timezone.timedelta(hours=2)
        reglages.save()
