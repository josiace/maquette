"""Commande de démonstration : étudiants fictifs, catégories et nominés."""
from django.core.management.base import BaseCommand

from vote.models import Category, Nominee, Student
from vote.services import normaliser_telephone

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


class Command(BaseCommand):
    help = "Crée des données de démonstration : 20 étudiants, 3 prix, 1 sondage."

    def handle(self, *args, **options):
        # Étudiants : numéros 70000000 à 70000019.
        for index, nom in enumerate(ETUDIANTS):
            Student.objects.get_or_create(
                phone=normaliser_telephone(f"700000{index:02d}"),
                defaults={"full_name": nom},
            )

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

        self.stdout.write(
            self.style.SUCCESS(
                f"Démo prête : {Student.objects.count()} étudiants, "
                f"{Category.objects.count()} catégories."
            )
        )
