"""Modèles de l'application de vote de la promotion Élite."""
import secrets
import uuid

from django.db import models

# Alphabet sans ambiguïté : pas de 0/O ni 1/I/L, pour éviter les confusions
# lorsqu'un étudiant saisit son code à la main ou le lit sur WhatsApp.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def generer_code_acces(longueur: int = 8) -> str:
    """Génère un code d'accès aléatoire (module secrets, jamais prévisible)."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(longueur))


class Student(models.Model):
    """Étudiant de la promotion, identifié par téléphone + code d'accès.

    Aucun compte utilisateur Django : la connexion se fait uniquement par
    téléphone + code, stocké en session.
    """

    full_name = models.CharField("nom complet", max_length=150)
    # Numéro normalisé au format +223XXXXXXXX (voir services.normaliser_telephone).
    phone = models.CharField("téléphone", max_length=16, unique=True)
    access_code = models.CharField(
        "code d'accès", max_length=8, unique=True, editable=False
    )
    # True dès que l'étudiant s'est connecté au moins une fois avec son code.
    code_used = models.BooleanField("code utilisé", default=False)
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        ordering = ["full_name"]
        verbose_name = "étudiant"
        verbose_name_plural = "étudiants"

    def save(self, *args, **kwargs):
        # Génération automatique du code à la création, avec contrôle d'unicité.
        if not self.access_code:
            self.access_code = self._code_unique()
        super().save(*args, **kwargs)

    @staticmethod
    def _code_unique() -> str:
        """Génère un code garanti absent de la base."""
        code = generer_code_acces()
        while Student.objects.filter(access_code=code).exists():
            code = generer_code_acces()
        return code

    def __str__(self):
        return f"{self.full_name} ({self.phone})"


class Category(models.Model):
    """Catégorie de vote : prix (« award ») ou sondage (« poll »)."""

    KIND_CHOICES = [
        ("award", "Prix"),
        ("poll", "Sondage"),
    ]
    STATUS_CHOICES = [
        ("draft", "Brouillon"),
        ("open", "Ouverte"),
        ("closed", "Fermée"),
        ("revealed", "Résultats révélés"),
    ]

    title = models.CharField("titre", max_length=200)
    description = models.TextField("description", blank=True)
    kind = models.CharField("type", max_length=10, choices=KIND_CHOICES, default="award")
    status = models.CharField("statut", max_length=10, choices=STATUS_CHOICES, default="draft")
    # Ordre d'affichage et de passage des catégories.
    position = models.PositiveIntegerField("position", default=0)
    # Pour les sondages : autoriser l'affichage des résultats en direct.
    show_live_results = models.BooleanField("résultats en direct", default=False)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "catégorie"
        verbose_name_plural = "catégories"

    def __str__(self):
        return self.title


class Nominee(models.Model):
    """Nominé dans une catégorie (personne ou proposition de sondage)."""

    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="nominees", verbose_name="catégorie"
    )
    name = models.CharField("nom", max_length=200)
    tagline = models.CharField("slogan", max_length=300, blank=True)
    photo = models.ImageField("photo", upload_to="candidate_photos/", blank=True, null=True)
    position = models.PositiveIntegerField("position", default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "nominé"
        verbose_name_plural = "nominés"

    def __str__(self):
        return f"{self.name} — {self.category.title}"


class Participation(models.Model):
    """Preuve qu'un étudiant a voté dans une catégorie.

    Ce modèle ne contient QUE la preuve du vote : le vote lui-même est dans
    Ballot, sans aucun lien vers l'étudiant, afin de garantir l'anonymat.
    """

    # PROTECT : on ne peut pas supprimer un étudiant ayant voté (sinon il
    # pourrait revoter après recréation avec le même numéro).
    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name="participations", verbose_name="étudiant"
    )
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="participations", verbose_name="catégorie"
    )
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        constraints = [
            # Un étudiant ne peut voter qu'une seule fois par catégorie.
            models.UniqueConstraint(
                fields=["student", "category"], name="unique_participation_par_categorie"
            )
        ]
        verbose_name = "participation"
        verbose_name_plural = "participations"

    def __str__(self):
        return f"{self.student.full_name} → {self.category.title}"


class Ballot(models.Model):
    """Vote anonyme.

    - Clé primaire UUID aléatoire (pas d'auto-incrément) : impossible de
      déduire l'ordre d'émission des votes depuis les identifiants.
    - Aucun champ date/heure : impossible de relier un vote à une personne
      via un horodatage.
    - Aucun lien vers Student : l'anonymat est structurel, pas seulement
      une règle d'affichage.
    """

    id = models.UUIDField(
        "identifiant", primary_key=True, default=uuid.uuid4, editable=False
    )
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="ballots", verbose_name="catégorie"
    )
    nominee = models.ForeignKey(
        Nominee, on_delete=models.CASCADE, related_name="ballots", verbose_name="nominé"
    )

    class Meta:
        verbose_name = "bulletin"
        verbose_name_plural = "bulletins"

    def __str__(self):
        return f"Bulletin {self.id}"


class EventSettings(models.Model):
    """Réglages globaux de l'événement (singleton : une seule ligne)."""

    title = models.CharField(
        "titre de l'événement", max_length=200, default="Vote de la promotion Élite"
    )
    # Heure de clôture : après cette heure, aucun vote n'est accepté,
    # même si une catégorie est restée « open ».
    voting_closes_at = models.DateTimeField("fin du vote", null=True, blank=True)
    # Mode gala : interface allégée pour le jour de la cérémonie.
    gala_mode = models.BooleanField("mode gala", default=False)

    class Meta:
        verbose_name = "réglages de l'événement"
        verbose_name_plural = "réglages de l'événement"

    def save(self, *args, **kwargs):
        # Singleton : toujours l'enregistrement d'identifiant 1.
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def charger(cls):
        """Retourne l'unique instance de réglages, en la créant si nécessaire."""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def delete(self, *args, **kwargs):
        # Empêche la suppression du singleton.
        pass

    def __str__(self):
        return self.title
