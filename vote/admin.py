"""Administration du site de vote (un seul superutilisateur)."""
import csv
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import ProtectedError
from django.http import HttpResponseRedirect
from django.urls import path, reverse
from django.utils.html import format_html

from .models import Ballot, Category, EventSettings, Nominee, Participation, Student
from .services import normaliser_telephone

# NB : le modèle Ballot n'est volontairement PAS enregistré dans l'admin.
# Aucune interface ne doit permettre de consulter les bulletins individuels.


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    """Gestion des étudiants : codes d'accès, import CSV, lien WhatsApp."""

    list_display = ("full_name", "phone", "access_code", "code_used", "a_vote", "lien_whatsapp")
    search_fields = ("full_name", "phone")
    list_filter = ("code_used",)
    actions = ("regenerer_code",)
    # Modèle sans dépendance à l'application d'authentification pour la vue liste.
    change_list_template = "admin/vote/student/change_list.html"

    @admin.display(description="A voté", boolean=True)
    def a_vote(self, obj: Student) -> bool:
        return obj.participations.exists()

    @admin.display(description="WhatsApp")
    def lien_whatsapp(self, obj: Student):
        """Bouton wa.me avec message prérempli (site + code), texte encodé."""
        numero_international = obj.phone.lstrip("+")
        texte = (
            f"Bonjour {obj.full_name}, voici votre accès au vote de la promotion Élite. "
            f"Site : {settings.SITE_URL} Votre code : {obj.access_code}"
        )
        url = f"https://wa.me/{numero_international}?text={quote(texte, safe='')}"
        return format_html('<a href="{}" target="_blank">Envoyer le code</a>', url)

    @admin.action(description="Régénérer le code")
    def regenerer_code(self, request, queryset):
        """Attribue un nouveau code unique aux étudiants sélectionnés."""
        total = 0
        for student in queryset:
            student.access_code = Student._code_unique()
            student.code_used = False
            student.save(update_fields=["access_code", "code_used"])
            total += 1
        self.message_user(request, f"{total} code(s) régénéré(s).", messages.SUCCESS)

    def delete_view(self, request, object_id, extra_context=None):
        # Un étudiant ayant voté ne peut pas être supprimé (on_delete=PROTECT
        # sur Participation) : message clair au lieu d'une erreur 500.
        student = self.get_object(request, object_id)
        if student is not None and student.participations.exists():
            self.message_user(
                request,
                "Suppression impossible : cet étudiant a déjà voté. "
                "La participation doit d'abord être supprimée par le staff.",
                messages.ERROR,
            )
            return HttpResponseRedirect(reverse("admin:vote_student_changelist"))
        try:
            return super().delete_view(request, object_id, extra_context)
        except ProtectedError:
            self.message_user(
                request,
                "Suppression impossible : cet étudiant a déjà voté.",
                messages.ERROR,
            )
            return HttpResponseRedirect(reverse("admin:vote_student_changelist"))

    def get_urls(self):
        # Vue personnalisée d'import CSV, accessible depuis la liste des étudiants.
        urls = super().get_urls()
        custom = [
            path(
                "importer-csv/",
                self.admin_site.admin_view(self.importer_csv),
                name="vote_student_importer_csv",
            ),
        ]
        return custom + urls

    def importer_csv(self, request):
        """Import d'étudiants depuis un CSV (colonnes : nom, téléphone).

        Produit un rapport : créés, doublons (déjà en base ou répétés dans le
        fichier), numéros invalides.
        """
        contexte = {"title": "Importer un CSV d'étudiants", "opts": self.model._meta}
        if request.method == "POST" and request.FILES.get("fichier_csv"):
            contenu = request.FILES["fichier_csv"].read()
            try:
                texte = contenu.decode("utf-8-sig")
            except UnicodeDecodeError:
                # Repli : fichiers Excel francophones souvent encodés en latin-1.
                try:
                    texte = contenu.decode("latin-1")
                except UnicodeDecodeError:
                    self.message_user(request, "Fichier illisible : encodage non reconnu.", messages.ERROR)
                    return HttpResponseRedirect(reverse("admin:vote_student_changelist"))

            # Détection automatique du séparateur (virgule ou point-virgule).
            try:
                dialecte = csv.Sniffer().sniff(texte.splitlines()[0], delimiters=",;")
                lignes = list(csv.reader(texte.splitlines(), dialecte))
            except (csv.Error, IndexError):
                lignes = list(csv.reader(texte.splitlines(), delimiter=";"))
            # Repli sur « ; » si aucun séparateur n'a scindé la première ligne.
            if lignes and len(lignes[0]) < 2:
                lignes = list(csv.reader(texte.splitlines(), delimiter=";"))

            # Détection d'un en-tête ; sinon on suppose nom, téléphone.
            if lignes and not any(ch.isdigit() for ch in "".join(lignes[0])):
                lignes = lignes[1:]

            crees, doublons, invalides = [], [], []
            vus_dans_fichier = set()
            with transaction.atomic():
                for numero_ligne, ligne in enumerate(lignes, start=2):
                    if not ligne or not any(cell.strip() for cell in ligne):
                        continue
                    nom = ligne[0].strip()
                    numero = ligne[1].strip() if len(ligne) > 1 else ""
                    normalise = normaliser_telephone(numero)
                    if not normalise or not nom:
                        invalides.append(f"ligne {numero_ligne} : « {numero} »")
                        continue
                    if (
                        Student.objects.filter(phone=normalise).exists()
                        or normalise in vus_dans_fichier
                    ):
                        doublons.append(f"ligne {numero_ligne} : {normalise}")
                        continue
                    vus_dans_fichier.add(normalise)
                    Student.objects.create(full_name=nom, phone=normalise)
                    crees.append(nom)

            if crees:
                self.message_user(
                    request, f"{len(crees)} étudiant(s) importé(s).", messages.SUCCESS
                )
            if doublons:
                self.message_user(
                    request, "Doublons ignorés : " + ", ".join(doublons), messages.WARNING
                )
            if invalides:
                self.message_user(
                    request, "Numéros invalides : " + ", ".join(invalides), messages.WARNING
                )
            return HttpResponseRedirect(reverse("admin:vote_student_changelist"))
        return render_admin_template(request, contexte)

    def has_import_permission(self, request):
        return request.user.is_superuser


class NomineeInline(admin.TabularInline):
    """Saisie des nominés directement dans la catégorie."""

    model = Nominee
    extra = 1
    fields = ("name", "tagline", "photo", "position")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """Gestion des catégories : statut, actions de cycle de vie, nominés."""

    list_display = ("title", "kind", "status", "position", "show_live_results")
    list_editable = ("status", "position", "show_live_results")
    list_filter = ("kind", "status")
    search_fields = ("title",)
    inlines = [NomineeInline]
    actions = ("ouvrir", "fermer", "reveler")
    # Aucun compteur de votes ici : les votes ne sont jamais exposés
    # tant que la catégorie n'est pas « revealed ».

    @admin.action(description="Ouvrir")
    def ouvrir(self, request, queryset):
        modifie = queryset.update(status="open")
        self.message_user(request, f"{modifie} catégorie(s) ouverte(s).", messages.SUCCESS)

    @admin.action(description="Fermer")
    def fermer(self, request, queryset):
        modifie = queryset.update(status="closed")
        self.message_user(request, f"{modifie} catégorie(s) fermée(s).", messages.SUCCESS)

    @admin.action(description="Révéler les résultats")
    def reveler(self, request, queryset):
        modifie = queryset.update(status="revealed")
        self.message_user(request, f"{modifie} catégorie(s) révélée(s).", messages.SUCCESS)

    def get_readonly_fields(self, request, obj=None):
        # Compteur de votes visible uniquement une fois la catégorie révélée.
        if obj and obj.status == "revealed":
            return ("compteur_votes",)
        return ()

    @admin.display(description="Nombre de votes")
    def compteur_votes(self, obj: Category) -> int:
        return obj.ballots.count()


@admin.register(Participation)
class ParticipationAdmin(admin.ModelAdmin):
    """Participations en lecture seule : preuve de vote, non modifiable."""

    list_display = ("student", "category", "created_at")
    list_filter = ("category",)
    search_fields = ("student__full_name", "student__phone")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventSettings)
class EventSettingsAdmin(admin.ModelAdmin):
    """Réglages de l'événement : un seul enregistrement (singleton)."""

    list_display = ("title", "voting_closes_at", "gala_mode")

    def has_add_permission(self, request):
        # L'enregistrement unique existe toujours : interdire toute création.
        return not EventSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


def render_admin_template(request, contexte):
    """Petit utilitaire : rendu du gabarit d'import dans l'admin."""
    from django.shortcuts import render

    return render(request, "admin/vote/student/import_csv.html", contexte)
