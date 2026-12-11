"""Vues côté étudiant : connexion, vote, résultats, et vue staff de résultats."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from . import services
from .forms import LoginForm, VoteForm
from .models import Category, Student

# Clé de session contenant l'identifiant de l'étudiant connecté.
SESSION_STUDENT = "student_id"


def _student_connecte(request):
    """Retourne l'étudiant connecté via session, ou None."""
    student_id = request.session.get(SESSION_STUDENT)
    if not student_id:
        return None
    return Student.objects.filter(pk=student_id).first()


def accueil(request):
    """Page d'accueil : état du vote et lien vers la connexion."""
    return render(request, "vote/accueil.html")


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
        return redirect("vote:categorie_courante")

    return render(request, "vote/voter.html", {"category": category, "form": form})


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
