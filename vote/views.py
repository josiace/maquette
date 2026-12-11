"""Vues côté étudiant : connexion, vote, résultats, écran gala, vue staff."""
import hashlib

from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from . import services
from .forms import LoginForm, VoteForm
from .models import Category, EventSettings, Student

# Clé de session contenant l'identifiant de l'étudiant connecté.
SESSION_STUDENT = "student_id"
# Empreinte SHA-256 du code d'accès stockée en session : si le code est
# régénéré, l'empreinte ne correspond plus et la session est invalidée.
SESSION_EMPREINTE = "code_fingerprint"


def _empreinte_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _student_connecte(request):
    """Retourne l'étudiant connecté via session, ou None.

    Si l'empreinte du code d'accès en session ne correspond plus au code
    actuel de l'étudiant (code régénéré), la session est vidée : déconnexion.
    """
    student_id = request.session.get(SESSION_STUDENT)
    if not student_id:
        return None
    student = Student.objects.filter(pk=student_id).first()
    if student is None:
        return None
    if request.session.get(SESSION_EMPREINTE) != _empreinte_code(student.access_code):
        request.session.flush()
        return None
    return student


def _categories_ouvertes():
    return list(Category.objects.filter(status="open").order_by("position", "id"))


def sante(request):
    """Health check léger pour Render (aucun accès base de données)."""
    from django.http import JsonResponse

    return JsonResponse({"status": "ok"})


def accueil(request):
    """Page d'accueil : état du vote (ouvert/clos), compte à rebours, catégories."""
    ouvert = not services.vote_ferme() and Category.objects.filter(status="open").exists()
    contexte = {
        "ouvert": ouvert,
        "clos": services.vote_ferme(),
        "fin_vote": fin_vote_iso(),
        "categories": Category.objects.filter(status="open").order_by("position", "id"),
    }
    return render(request, "vote/accueil.html", contexte)


def fin_vote_iso():
    """Date de fin du vote au format ISO 8601 pour le compte à rebours JS."""
    fin = EventSettings.charger().voting_closes_at
    return fin.isoformat() if fin else ""


@require_http_methods(["GET", "POST"])
def login(request):
    """Connexion par téléphone + code, avec limitation par numéro (pas par IP :
    derrière un proxy, tous les utilisateurs partagent la même adresse)."""
    if request.method == "POST":
        form = LoginForm(request.POST)
        if form.is_valid():
            numero = form.cleaned_data["phone"]
            code = form.cleaned_data["access_code"]
            if services.tentative_bloquee(numero):
                messages.error(request, "Trop de tentatives. Réessayez dans 10 minutes.")
            else:
                student = Student.objects.filter(phone=numero, access_code=code).first()
                if student is None:
                    services.enregistrer_echec(numero)
                    messages.error(request, "Téléphone ou code incorrect.")
                else:
                    services.reinitialiser_tentatives(numero)
                    student.code_used = True
                    student.save(update_fields=["code_used"])
                    request.session[SESSION_STUDENT] = student.pk
                    request.session[SESSION_EMPREINTE] = _empreinte_code(student.access_code)
                    # Rotation de la clé de session après connexion.
                    request.session.cycle_key()
                    return redirect("vote:categorie_courante")
    else:
        form = LoginForm()
    return render(request, "vote/login.html", {"form": form})


def logout(request):
    """Déconnexion : vide entièrement la session."""
    request.session.flush()
    return redirect("vote:accueil")


def categorie_courante(request):
    """Redirige vers la première catégorie ouverte que l'étudiant n'a pas votée."""
    student = _student_connecte(request)
    if student is None:
        return redirect("vote:login")
    deja_votees = set(student.participations.values_list("category_id", flat=True))
    categorie = (
        Category.objects.filter(status="open")
        .exclude(id__in=deja_votees)
        .order_by("position", "id")
        .first()
    )
    if categorie is None:
        # Toutes les catégories ouvertes sont votées (ou aucune n'est ouverte).
        return redirect("vote:termine")
    return redirect("vote:voter", pk=categorie.pk)


@require_http_methods(["GET", "POST"])
def voter(request, pk):
    """Vue de vote : une seule catégorie ouverte à la fois, vote définitif."""
    student = _student_connecte(request)
    if student is None:
        return redirect("vote:login")
    category = get_object_or_404(Category, pk=pk)

    if services.vote_ferme():
        messages.error(request, "Le vote est terminé.")
        return redirect("vote:termine")
    if category.status != "open":
        messages.error(request, "Cette catégorie n'est pas ouverte au vote.")
        return redirect("vote:categorie_courante")
    if student.participations.filter(category=category).exists():
        messages.error(request, "Vous avez déjà voté dans cette catégorie.")
        return redirect("vote:categorie_courante")

    form = VoteForm(category, request.POST or None)
    if request.method == "POST" and form.is_valid():
        nominee = form.cleaned_data["nominee"]
        try:
            services.enregistrer_vote(student, category, nominee)
        except services.VoteError as erreur:
            # Double vote, catégorie fermée ou clôture survenue entre-temps :
            # refus propre avec message.
            messages.error(request, str(erreur))
            return redirect("vote:categorie_courante")
        messages.success(request, "Votre vote a bien été enregistré.")
        return redirect("vote:vote_confirme")

    # Progression calculée côté serveur : position de la catégorie parmi les
    # catégories ouvertes et nombre de catégories ouvertes déjà votées.
    ouvertes = _categories_ouvertes()
    deja_votees = set(student.participations.values_list("category_id", flat=True))
    etape = ouvertes.index(category) + 1 if category in ouvertes else 0
    votees_ouvertes = len(deja_votees & {c.id for c in ouvertes})
    contexte = {
        "category": category,
        "form": form,
        "etape": etape,
        "total_etapes": len(ouvertes),
        "progression": round(votees_ouvertes * 100 / len(ouvertes)) if ouvertes else 0,
    }
    return render(request, "vote/voter.html", contexte)


def vote_confirme(request):
    """Écran de confirmation animé, puis passage à la catégorie suivante."""
    student = _student_connecte(request)
    if student is None:
        return redirect("vote:login")
    deja_votees = set(student.participations.values_list("category_id", flat=True))
    prochaine = (
        Category.objects.filter(status="open")
        .exclude(id__in=deja_votees)
        .order_by("position", "id")
        .first()
    )
    prochaine_url = (
        reverse("vote:voter", args=[prochaine.pk]) if prochaine else reverse("vote:termine")
    )
    return render(
        request,
        "vote/vote_confirme.html",
        {"prochaine_url": prochaine_url, "prochaine_titre": prochaine.title if prochaine else ""},
    )


def termine(request):
    """Écran de fin : toutes les catégories ouvertes ont été votées."""
    student = _student_connecte(request)
    if student is None:
        return redirect("vote:login")
    return render(request, "vote/termine.html")


def resultats(request, pk):
    """Résultats d'une catégorie côté étudiant, uniquement si visibles.

    Visible si la catégorie est « revealed », ou pour un sondage avec
    show_live_results. Sinon, aucune donnée n'est exposée.
    """
    student = _student_connecte(request)
    if student is None:
        return redirect("vote:login")
    category = get_object_or_404(Category, pk=pk)
    visible = category.status == "revealed" or (
        category.kind == "poll" and category.show_live_results
    )
    if not visible:
        # Jamais de résultats avant la révélation officielle.
        raise Http404("Résultats non disponibles.")
    total, lignes = services.resultats_categorie(category)
    return render(
        request, "vote/resultats.html", {"category": category, "total": total, "lignes": lignes}
    )


def resultat_staff(request, pk):
    """Vue réservée au staff : résultats d'une catégorie révélée uniquement."""
    if not request.user.is_staff:
        return redirect(reverse("admin:index"))
    category = get_object_or_404(Category, pk=pk)
    if category.status != "revealed":
        # Aucun affichage avant la révélation officielle.
        raise Http404("Résultats non révélés.")
    total, lignes = services.resultats_categorie(category)
    return render(
        request,
        "vote/resultat_staff.html",
        {"category": category, "total": total, "lignes": lignes},
    )


# --- Écran gala (étape 3) ---------------------------------------------------

def _redirection_gala(request):
    """Redirige vers la connexion admin si l'utilisateur n'est pas du staff."""
    if not request.user.is_staff:
        return redirect(reverse("admin:login"))
    return None


def gala(request):
    """Tableau de bord gala : liste des catégories et de leur statut."""
    blocage = _redirection_gala(request)
    if blocage:
        return blocage
    categories = list(Category.objects.order_by("position", "id"))
    return render(request, "vote/gala.html", {"categories": categories})


def _donnees_gala(category: Category):
    """Résultats d'une catégorie révélée, formatés pour l'écran gala."""
    total, lignes = services.resultats_categorie(category)
    return {
        "titre": category.title,
        "kind": category.kind,
        "total": total,
        "lignes": [
            {
                "id": ligne["nominee"].id,
                "nom": ligne["nominee"].name,
                "photo": ligne["nominee"].photo.url if ligne["nominee"].photo else None,
                "votes": ligne["votes"],
                "pourcentage": ligne["pourcentage"],
            }
            for ligne in lignes
        ],
    }


def gala_categorie(request, pk):
    """Grand écran de cérémonie : résultats d'une catégorie révélée, plein écran."""
    blocage = _redirection_gala(request)
    if blocage:
        return blocage
    category = get_object_or_404(Category, pk=pk)
    if category.status != "revealed":
        raise Http404("Résultats non révélés.")
    revelees = list(Category.objects.filter(status="revealed").order_by("position", "id"))
    index = revelees.index(category)
    contexte = _donnees_gala(category)
    contexte.update(
        {
            "category": category,
            "precedente": revelees[index - 1] if index > 0 else None,
            "suivante": revelees[index + 1] if index + 1 < len(revelees) else None,
            "numero": index + 1,
            "total_categories": len(revelees),
        }
    )
    return render(request, "vote/gala_categorie.html", contexte)


def gala_data(request, pk):
    """JSON d'auto-rafraîchissement de l'écran gala (résultats révélés only)."""
    blocage = _redirection_gala(request)
    if blocage:
        return JsonResponse({"erreur": "accès réservé au staff"}, status=403)
    category = get_object_or_404(Category, pk=pk)
    if category.status != "revealed":
        return JsonResponse({"erreur": "non révélée"}, status=404)
    return JsonResponse(_donnees_gala(category))
