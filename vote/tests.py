"""Tests du site de vote : anonymat, règles de vote, limitation, import CSV."""
import os
import tempfile
import uuid

from django.contrib import admin as django_admin
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.db.models import ProtectedError
from django.utils import timezone

from .models import Ballot, Category, EventSettings, Nominee, Participation, Student
from .services import (
    MAX_ESSAIS,
    VoteDejaEffectueError,
    enregistrer_vote,
    normaliser_telephone,
)

MEDIA_TMP = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class VoteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = Student.objects.create(
            full_name="Aminata Traoré", phone=normaliser_telephone("76123456")
        )
        self.category = Category.objects.create(
            title="Étudiant·e de l'année", kind="award", status="open"
        )
        self.nominee = Nominee.objects.create(category=self.category, name="Boubacar Sidibé")
        self.autre_categorie = Category.objects.create(title="Prix créativité", status="open")
        self.nominee_autre = Nominee.objects.create(
            category=self.autre_categorie, name="Fatoumata Diallo"
        )

    def se_connecter(self):
        return self.client.post(
            reverse("vote:login"),
            {"phone": "76123456", "access_code": self.student.access_code},
        )

    def test_normalisation_telephone(self):
        self.assertEqual(normaliser_telephone("76 12 34 56"), "+22376123456")
        self.assertEqual(normaliser_telephone("0022376123456"), "+22376123456")
        self.assertEqual(normaliser_telephone("+223 76 12 34 56"), "+22376123456")
        self.assertEqual(normaliser_telephone("12345"), "")

    def test_double_vote_bloque(self):
        enregistrer_vote(self.student, self.category, self.nominee)
        with self.assertRaises(VoteDejaEffectueError):
            enregistrer_vote(self.student, self.category, self.nominee)
        # Un seul bulletin malgré la seconde tentative.
        self.assertEqual(Ballot.objects.filter(category=self.category).count(), 1)

    def test_vote_refuse_si_categorie_fermee(self):
        self.category.status = "closed"
        self.category.save()
        with self.assertRaises(Exception):
            enregistrer_vote(self.student, self.category, self.nominee)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_vote_refuse_apres_cloture(self):
        reglages = EventSettings.charger()
        reglages.voting_closes_at = timezone.now() - timezone.timedelta(hours=1)
        reglages.save()
        with self.assertRaises(Exception):
            enregistrer_vote(self.student, self.category, self.nominee)
        self.assertEqual(Ballot.objects.count(), 0)

    def test_nominee_autre_categorie_refuse(self):
        with self.assertRaises(Exception):
            enregistrer_vote(self.student, self.category, self.nominee_autre)
        self.assertEqual(Ballot.objects.count(), 0)
        self.assertFalse(Participation.objects.exists())

    def test_ballot_sans_lien_etudiant(self):
        """Le bulletin ne doit contenir aucun lien vers Student ni horodatage."""
        enregistrer_vote(self.student, self.category, self.nominee)
        champs = {f.name for f in Ballot._meta.get_fields()}
        self.assertEqual(champs, {"id", "category", "nominee"})
        bulletin = Ballot.objects.first()
        self.assertIsInstance(bulletin.id, uuid.UUID)

    def test_connexion_et_vote_via_http(self):
        reponse = self.se_connecter()
        self.assertRedirects(
            reponse, reverse("vote:categorie_courante"), fetch_redirect_response=False
        )
        page = self.client.get(reverse("vote:voter", args=[self.category.pk]))
        self.assertContains(page, self.nominee.name)
        self.client.post(
            reverse("vote:voter", args=[self.category.pk]), {"nominee": self.nominee.pk}
        )
        self.assertEqual(Ballot.objects.count(), 1)
        self.assertTrue(
            Participation.objects.filter(student=self.student, category=self.category).exists()
        )

    def test_double_vote_via_http(self):
        self.se_connecter()
        self.client.post(
            reverse("vote:voter", args=[self.category.pk]), {"nominee": self.nominee.pk}
        )
        reponse = self.client.post(
            reverse("vote:voter", args=[self.category.pk]), {"nominee": self.nominee.pk}, follow=True
        )
        self.assertContains(reponse, "déjà voté")
        self.assertEqual(Ballot.objects.count(), 1)

    def test_blocage_apres_5_tentatives(self):
        for _ in range(MAX_ESSAIS):
            reponse = self.client.post(
                reverse("vote:login"),
                {"phone": "76123456", "access_code": "MAUVAIS1"},
            )
            self.assertContains(reponse, "incorrect")
        # 6e tentative : même avec le bon code, la connexion est refusée.
        reponse = self.client.post(
            reverse("vote:login"),
            {"phone": "76123456", "access_code": self.student.access_code},
        )
        self.assertContains(reponse, "Trop de tentatives")
        # Aucune session d'étudiant créée.
        self.assertNotIn("student_id", self.client.session)

    def test_blocage_par_numero_uniquement(self):
        """Un numéro bloqué n'empêche pas les autres numéros de se connecter."""
        autre = Student.objects.create(
            full_name="Autre Étudiant", phone=normaliser_telephone("76999999")
        )
        for _ in range(MAX_ESSAIS):
            self.client.post(
                reverse("vote:login"),
                {"phone": "76123456", "access_code": "MAUVAIS1"},
            )
        reponse = self.client.post(
            reverse("vote:login"),
            {"phone": "76999999", "access_code": autre.access_code},
        )
        self.assertRedirects(
            reponse, reverse("vote:categorie_courante"), fetch_redirect_response=False
        )

    def test_resultats_invisibles_avant_revelation(self):
        enregistrer_vote(self.student, self.category, self.nominee)
        self.se_connecter()
        reponse = self.client.get(reverse("vote:resultats", args=[self.category.pk]))
        self.assertEqual(reponse.status_code, 404)
        self.category.status = "revealed"
        self.category.save()
        reponse = self.client.get(reverse("vote:resultats", args=[self.category.pk]))
        self.assertContains(reponse, "100")

    def test_sondage_resultats_en_direct(self):
        sondage = Category.objects.create(
            title="Thème du gala", kind="poll", status="open", show_live_results=True
        )
        option = Nominee.objects.create(category=sondage, name="Bal masqué")
        enregistrer_vote(self.student, sondage, option)
        self.se_connecter()
        reponse = self.client.get(reverse("vote:resultats", args=[sondage.pk]))
        self.assertContains(reponse, "Bal masqué")

    def test_photo_affichee_dans_la_page_de_vote(self):
        from io import BytesIO

        from PIL import Image

        tampon = BytesIO()
        Image.new("RGB", (10, 10), "red").save(tampon, format="PNG")
        photo = SimpleUploadedFile("test.png", tampon.getvalue(), content_type="image/png")
        nominee_photo = Nominee.objects.create(
            category=self.category, name="Avec Photo", photo=photo
        )
        self.se_connecter()
        page = self.client.get(reverse("vote:voter", args=[self.category.pk]))
        self.assertContains(page, '<img class="nommine-photo"')
        self.assertContains(page, nominee_photo.photo.url)
        # Le nominé sans photo n'affiche pas d'image.
        page = self.client.get(reverse("vote:voter", args=[self.category.pk]))
        self.assertEqual(page.content.decode().count("nommine-photo"), 1)

    def test_noindex_sur_pages_privees(self):
        reponse = self.client.get(reverse("vote:login"))
        self.assertContains(reponse, 'name="robots" content="noindex"')
        reponse = self.client.get(reverse("vote:accueil"))
        self.assertNotContains(reponse, 'name="robots"')


class FrontTests(TestCase):
    """Rendu des pages, SEO (OG/noindex), progression et sécurité de session."""

    def setUp(self):
        cache.clear()
        self.student = Student.objects.create(
            full_name="Aminata Traoré", phone=normaliser_telephone("76123456")
        )
        self.categorie_a = Category.objects.create(title="Prix A", status="open", position=1)
        self.categorie_b = Category.objects.create(title="Prix B", status="open", position=2)
        self.nominee = Nominee.objects.create(category=self.categorie_a, name="Boubacar Sidibé")

    def se_connecter(self):
        return self.client.post(
            reverse("vote:login"),
            {"phone": "76123456", "access_code": self.student.access_code},
        )

    def test_health_check_sans_base(self):
        reponse = self.client.get(reverse("vote:sante"))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.json(), {"status": "ok"})

    def test_accueil_rend_avec_og_sans_noindex(self):
        reponse = self.client.get(reverse("vote:accueil"))
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, 'property="og:title"')
        self.assertContains(reponse, 'name="twitter:card"')
        self.assertContains(reponse, 'name="description"')
        self.assertContains(reponse, "og-elite.png")
        self.assertNotContains(reponse, 'name="robots"')

    def test_noindex_sur_toutes_les_autres_pages(self):
        self.se_connecter()
        urls = [
            reverse("vote:login"),
            reverse("vote:voter", args=[self.categorie_a.pk]),
            reverse("vote:termine"),
            reverse("vote:vote_confirme"),
        ]
        for url in urls:
            reponse = self.client.get(url)
            self.assertEqual(reponse.status_code, 200, url)
            self.assertContains(reponse, 'name="robots" content="noindex"', msg_prefix=url)

    def test_progression_categories_ouvertes(self):
        self.se_connecter()
        # Première catégorie ouverte : 1 / 2.
        page = self.client.get(reverse("vote:voter", args=[self.categorie_a.pk]))
        self.assertContains(page, "Catégorie <span class=\"etapes-courant\">1</span>")
        self.assertContains(page, "/ <span class=\"etapes-total\">2</span>")
        # Après le vote, la suivante : 2 / 2.
        self.client.post(
            reverse("vote:voter", args=[self.categorie_a.pk]), {"nominee": self.nominee.pk}
        )
        page = self.client.get(reverse("vote:voter", args=[self.categorie_b.pk]))
        self.assertContains(page, "Catégorie <span class=\"etapes-courant\">2</span>")
        self.assertContains(page, "/ <span class=\"etapes-total\">2</span>")

    def test_session_invalidee_apres_regeneration_code(self):
        self.se_connecter()
        # L'étudiant est connecté et accède au vote.
        reponse = self.client.get(reverse("vote:categorie_courante"))
        self.assertEqual(reponse.status_code, 302)
        # Régénération du code (comme via l'action admin) : session invalidée.
        self.student.access_code = "NOUVEAU1"
        self.student.save(update_fields=["access_code"])
        reponse = self.client.get(reverse("vote:categorie_courante"))
        self.assertRedirects(reponse, reverse("vote:login"))
        self.assertNotIn("student_id", self.client.session)

    def test_accueil_votes_clos_avec_cadenas(self):
        reglages = EventSettings.charger()
        reglages.voting_closes_at = timezone.now() - timezone.timedelta(hours=1)
        reglages.save()
        reponse = self.client.get(reverse("vote:accueil"))
        self.assertContains(reponse, "LES VOTES SONT CLOS")
        self.assertContains(reponse, "cadenas")


class GalaTests(TestCase):
    """Écran gala : accès staff, révélation obligatoire, auto-rafraîchissement."""

    def setUp(self):
        cache.clear()
        self.student = Student.objects.create(
            full_name="Aminata Traoré", phone=normaliser_telephone("76123456")
        )
        self.category = Category.objects.create(title="Prix A", status="open")
        self.nominee = Nominee.objects.create(category=self.category, name="Boubacar Sidibé")
        enregistrer_vote(self.student, self.category, self.nominee)
        self.category.status = "revealed"
        self.category.save(update_fields=["status"])

    def test_acces_reserve_au_staff(self):
        reponse = self.client.get(reverse("vote:gala"))
        self.assertRedirects(reponse, reverse("admin:login"))
        reponse = self.client.get(reverse("vote:gala_categorie", args=[self.category.pk]))
        self.assertRedirects(reponse, reverse("admin:login"))
        reponse = self.client.get(reverse("vote:gala_data", args=[self.category.pk]))
        self.assertEqual(reponse.status_code, 403)

    def test_gala_categorie_revelee_seulement(self):
        User.objects.create_superuser("admin", "a@a.com", "motdepasse")
        self.client.force_login(User.objects.get(username="admin"))
        reponse = self.client.get(reverse("vote:gala_categorie", args=[self.category.pk]))
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "Prix A")
        self.assertContains(reponse, "Boubacar Sidibé")
        self.assertContains(reponse, "gala-ligne vainqueur")
        # Catégorie non révélée : 404, jamais de résultats.
        fermee = Category.objects.create(title="Prix B", status="closed")
        Nominee.objects.create(category=fermee, name="Quelqu'un")
        reponse = self.client.get(reverse("vote:gala_categorie", args=[fermee.pk]))
        self.assertEqual(reponse.status_code, 404)

    def test_gala_data_json(self):
        User.objects.create_superuser("admin", "a@a.com", "motdepasse")
        self.client.force_login(User.objects.get(username="admin"))
        reponse = self.client.get(reverse("vote:gala_data", args=[self.category.pk]))
        self.assertEqual(reponse.status_code, 200)
        donnees = reponse.json()
        self.assertEqual(donnees["total"], 1)
        self.assertEqual(donnees["lignes"][0]["nom"], "Boubacar Sidibé")
        self.assertEqual(donnees["lignes"][0]["votes"], 1)
        self.assertEqual(donnees["lignes"][0]["pourcentage"], 100.0)

    def test_seed_demo_admin_et_votes_fictifs(self):
        from django.core.management import call_command

        from vote.management.commands.seed_demo import ADMIN_PASSWORD

        call_command("seed_demo", votes_fictifs=True, verbosity=0)
        # Superuser prêt sans aucune action manuelle.
        self.assertTrue(User.objects.filter(username="admin", is_superuser=True).exists())
        self.assertTrue(User.objects.get(username="admin").check_password(ADMIN_PASSWORD))
        # Deux prix révélés, sondage ouvert, bulletins présents.
        self.assertEqual(
            Category.objects.filter(
                title__in=[
                    "Étudiant·e de l'année",
                    "Meilleur·elle esprit d'équipe",
                    "Prix de la créativité",
                ],
                status="revealed",
            ).count(),
            2,
        )
        self.assertEqual(
            Category.objects.filter(kind="poll", status="open", show_live_results=True).count(), 1
        )
        self.assertGreater(Ballot.objects.count(), 0)


class EnsureSuperuserTests(TestCase):
    """Création de l'admin de production via l'environnement (Render gratuit)."""

    def call_avec_env(self, **env):
        from unittest import mock

        from django.core.management import call_command

        with mock.patch.dict(os.environ, env, clear=False):
            call_command("ensure_superuser", verbosity=0)

    def test_cree_le_superuser_depuis_lenvironnement(self):
        self.call_avec_env(
            DJANGO_SUPERUSER_USERNAME="adminprod",
            DJANGO_SUPERUSER_EMAIL="admin@elite.ml",
            DJANGO_SUPERUSER_PASSWORD="mot-de-passe-long-et-unique",
        )
        admin = User.objects.get(username="adminprod")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password("mot-de-passe-long-et-unique"))

    def test_idempotent_et_mdp_jamais_ecrase(self):
        User.objects.create_superuser("adminprod", "a@elite.ml", "ancien-mot-de-passe")
        self.call_avec_env(
            DJANGO_SUPERUSER_USERNAME="adminprod",
            DJANGO_SUPERUSER_PASSWORD="nouveau-mot-de-passe",
        )
        # Un seul compte, mot de passe d'origine conservé.
        self.assertEqual(User.objects.filter(username="adminprod").count(), 1)
        self.assertTrue(User.objects.get(username="adminprod").check_password("ancien-mot-de-passe"))

    def test_demo_seed_active_avec_env(self):
        from django.core.management import call_command
        from unittest import mock

        from vote.models import Category

        with mock.patch.dict(os.environ, {"DEMO_SEED": "1"}, clear=False):
            call_command("demo_seed", verbosity=0)
        self.assertGreater(Category.objects.count(), 0)
        self.assertGreater(Ballot.objects.count(), 0)

    def test_demo_seed_inactif_sans_env(self):
        from django.core.management import call_command
        from unittest import mock

        from vote.models import Category

        with mock.patch.dict(os.environ, {}, clear=True):
            call_command("demo_seed", verbosity=0)
        self.assertEqual(Category.objects.count(), 0)

    def test_sans_variables_aucun_compte_cree(self):
        from unittest import mock

        from django.core.management import call_command

        with mock.patch.dict(os.environ, {}, clear=True):
            call_command("ensure_superuser", verbosity=0)
        self.assertEqual(User.objects.count(), 0)


class AdminTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("admin", "admin@example.com", "motdepasse")
        self.client_admin = Client()
        self.client_admin.force_login(User.objects.get(username="admin"))
        self.category = Category.objects.create(title="Étudiant·e de l'année", status="open")
        self.nominee = Nominee.objects.create(category=self.category, name="Boubacar Sidibé")

    def test_ballot_absent_de_l_admin(self):
        self.assertNotIn(Ballot, django_admin.site._registry)

    def test_import_csv_avec_doublons(self):
        Student.objects.create(full_name="Déjà Là", phone=normaliser_telephone("70000001"))
        csv_contenu = (
            "nom,téléphone\n"
            "Nouvel Étudiant,70000002\n"
            "Déjà Là,70000001\n"          # doublon en base
            "Doublon Fichier,70000002\n"  # doublon dans le fichier
            "Numéro Faux,12345\n"         # numéro invalide
        ).encode("utf-8")
        fichier = SimpleUploadedFile("etudiants.csv", csv_contenu, content_type="text/csv")
        url = reverse("admin:vote_student_importer_csv")
        reponse = self.client_admin.post(url, {"fichier_csv": fichier}, follow=True)
        # Un seul étudiant créé, les autres ignorés.
        self.assertTrue(Student.objects.filter(full_name="Nouvel Étudiant").exists())
        self.assertEqual(
            Student.objects.filter(full_name__in=["Déjà Là", "Nouvel Étudiant"]).count(), 2
        )
        messages = [str(m) for m in reponse.context["messages"]]
        self.assertTrue(any("Doublons" in m for m in messages))
        self.assertTrue(any("invalides" in m for m in messages))

    def test_import_csv_point_virgule_et_latin1(self):
        """CSV à séparateur « ; » encodé en latin-1 (format Excel francophone)."""
        csv_contenu = (
            "nom;téléphone\n"
            "Sékou N'téra;70000010\n"
            "Aïcha Traoré;70000011\n"
        ).encode("latin-1")
        fichier = SimpleUploadedFile("etudiants.csv", csv_contenu, content_type="text/csv")
        url = reverse("admin:vote_student_importer_csv")
        self.client_admin.post(url, {"fichier_csv": fichier}, follow=True)
        self.assertTrue(Student.objects.filter(phone="+22370000010").exists())
        etudiant = Student.objects.get(phone="+22370000011")
        self.assertEqual(etudiant.full_name, "Aïcha Traoré")
        # Code d'accès généré automatiquement à l'import.
        self.assertEqual(len(etudiant.access_code), 8)

    def test_compteur_votes_cache_avant_revelation(self):
        etudiant = Student.objects.create(
            full_name="Votant", phone=normaliser_telephone("70000003")
        )
        enregistrer_vote(etudiant, self.category, self.nominee)
        url = reverse("admin:vote_category_change", args=[self.category.pk])
        page = self.client_admin.get(url)
        # Le nombre de votes n'apparaît nulle part avant la révélation.
        self.assertNotContains(page, "Nombre de votes")
        self.category.status = "revealed"
        self.category.save()
        page = self.client_admin.get(url)
        self.assertContains(page, "Nombre de votes")

    def test_suppression_etudiant_ayant_vote_protegee(self):
        """PROTECT : un étudiant ayant voté ne peut pas être supprimé."""
        etudiant = Student.objects.create(
            full_name="Votant Protégé", phone=normaliser_telephone("70000020")
        )
        enregistrer_vote(etudiant, self.category, self.nominee)
        with self.assertRaises(ProtectedError):
            etudiant.delete()
        # Via l'admin : message clair, pas d'erreur 500, étudiant toujours là.
        url = reverse("admin:vote_student_delete", args=[etudiant.pk])
        reponse = self.client_admin.post(url, {"post": "yes"}, follow=True)
        self.assertContains(reponse, "Suppression impossible")
        self.assertTrue(Student.objects.filter(pk=etudiant.pk).exists())
        # Un étudiant n'ayant pas voté reste supprimable.
        autre = Student.objects.create(
            full_name="Sans Vote", phone=normaliser_telephone("70000021")
        )
        autre.delete()
        self.assertFalse(Student.objects.filter(pk=autre.pk).exists())

    def test_action_regenerer_code(self):
        etudiant = Student.objects.create(
            full_name="À Régénérer", phone=normaliser_telephone("70000030")
        )
        ancien_code = etudiant.access_code
        etudiant.code_used = True
        etudiant.save(update_fields=["code_used"])
        url = reverse("admin:vote_student_changelist")
        self.client_admin.post(
            url,
            {"action": "regenerer_code", "_selected_action": [etudiant.pk]},
            follow=True,
        )
        etudiant.refresh_from_db()
        self.assertNotEqual(etudiant.access_code, ancien_code)
        self.assertEqual(len(etudiant.access_code), 8)
        self.assertFalse(etudiant.code_used)

    def test_lien_whatsapp_encodage_et_site(self):
        from urllib.parse import quote

        from django.conf import settings

        etudiant = Student.objects.create(
            full_name="Awa & Fils École", phone=normaliser_telephone("76000099")
        )
        model_admin = django_admin.site._registry[Student]
        html = str(model_admin.lien_whatsapp(etudiant))
        self.assertIn(f'https://wa.me/{etudiant.phone.lstrip("+")}?text=', html)
        # Le « & » et l'accent sont encodés, jamais bruts.
        self.assertIn("%26", html)
        self.assertIn(quote("É", safe=""), html)
        self.assertNotIn("Awa &", html)
        # Le message contient le site et le code.
        attendu = quote(
            f"Bonjour {etudiant.full_name}, voici votre accès au vote de la promotion Élite. "
            f"Site : {settings.SITE_URL} Votre code : {etudiant.access_code}",
            safe="",
        )
        self.assertIn(attendu, html)

    def test_participation_lecture_seule(self):
        model_admin = django_admin.site._registry[Participation]
        self.assertFalse(model_admin.has_add_permission(None))
        self.assertFalse(model_admin.has_change_permission(None))
        self.assertFalse(model_admin.has_delete_permission(None))
