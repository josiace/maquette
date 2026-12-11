"""Logique métier du vote : normalisation, limitation de tentatives, bulletin."""
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from .models import Ballot, Category, EventSettings, Nominee, Participation

# Limitation des tentatives de connexion : 5 essais, blocage de 10 minutes.
MAX_ESSAIS = 5
DUREE_BLOCAGE = 10 * 60  # secondes


def normaliser_telephone(brut: str) -> str:
    """Normalise un numéro malien au format +223XXXXXXXX.

    Accepte les formats « 76 12 34 56 », « 0022376123456 », « +223 76 12 34 56 ».
    Retourne une chaîne vide si le numéro est invalide.
    """
    chiffres = "".join(c for c in (brut or "") if c.isdigit())
    # Retire l'indicatif international s'il est présent.
    if chiffres.startswith("00223"):
        chiffres = chiffres[5:]
    elif chiffres.startswith("223") and len(chiffres) == 11:
        chiffres = chiffres[3:]
    # Un numéro malien national comporte exactement 8 chiffres.
    if len(chiffres) != 8:
        return ""
    return f"+223{chiffres}"


def _cle_tentatives(numero: str, ip: str) -> tuple[str, str]:
    """Clés de cache pour le compteur d'essais (par numéro et par IP)."""
    return f"login_essais:{numero}", f"login_essais:{ip}"


def tentative_bloquee(numero: str, ip: str) -> bool:
    """True si le numéro ou l'adresse IP est actuellement bloqué."""
    cle_num, cle_ip = _cle_tentatives(numero, ip)
    return cache.get(cle_num, 0) >= MAX_ESSAIS or cache.get(cle_ip, 0) >= MAX_ESSAIS


def enregistrer_echec(numero: str, ip: str) -> None:
    """Compte un essai raté ; chaque échec repousse l'expiration de 10 minutes."""
    cle_num, cle_ip = _cle_tentatives(numero, ip)
    for cle, courant in ((cle_num, cache.get(cle_num, 0)), (cle_ip, cache.get(cle_ip, 0))):
        cache.set(cle, courant + 1, DUREE_BLOCAGE)


def reinitialiser_tentatives(numero: str, ip: str) -> None:
    """Réinitialise les compteurs après une connexion réussie."""
    cle_num, cle_ip = _cle_tentatives(numero, ip)
    cache.delete(cle_num)
    cache.delete(cle_ip)


def vote_ferme() -> bool:
    """True si l'heure de clôture globale de l'événement est passée."""
    fin = EventSettings.charger().voting_closes_at
    if fin is None:
        return False
    return timezone.now() > fin


class VoteError(Exception):
    """Erreur de vote générique (message affiché à l'étudiant)."""


class CategorieFermeeError(VoteError):
    """La catégorie n'est pas ouverte."""


class VoteFermeeError(VoteError):
    """L'heure de clôture de l'événement est passée."""


class VoteDejaEffectueError(VoteError):
    """L'étudiant a déjà voté dans cette catégorie."""


class NomineeInvalideError(VoteError):
    """Le nominé n'appartient pas à la catégorie votée."""


@transaction.atomic
def enregistrer_vote(student, category: Category, nominee: Nominee) -> None:
    """Enregistre un vote de manière atomique et refuse les cas invalides.

    - Crée Participation (preuve du vote) et Ballot (bulletin anonyme) ensemble.
    - Si l'étudiant a déjà voté : IntegrityError -> VoteDejaEffectueError.
    - Vérifie que la catégorie est « open », que le vote global n'est pas
      clôturé, et que le nominé appartient bien à cette catégorie.
    """
    if category.status != "open":
        raise CategorieFermeeError("Cette catégorie n'accepte pas de vote.")
    if vote_ferme():
        raise VoteFermeeError("Le vote est terminé.")
    if nominee.category_id != category.id:
        raise NomineeInvalideError("Ce nominé n'appartient pas à cette catégorie.")

    try:
        Participation.objects.create(student=student, category=category)
    except IntegrityError:
        # La participation existe déjà : double vote refusé, sans créer de bulletin.
        raise VoteDejaEffectueError("Vous avez déjà voté dans cette catégorie.")

    # Aucun lien vers Student ici : le bulletin reste totalement anonyme.
    Ballot.objects.create(category=category, nominee=nominee)


def resultats_categorie(category: Category):
    """Compte et classe les votes d'une catégorie.

    Retourne (total, lignes) où chaque ligne contient le nominé, son nombre de
    votes et son pourcentage, triée du plus voté au moins voté. À n'afficher
    aux étudiants que si la catégorie est « revealed » (ou sondage avec
    show_live_results).
    """
    total = category.ballots.count()
    compteur = {
        v["nominee_id"]: v["total"]
        for v in category.ballots.values("nominee_id").annotate(total=Count("id"))
    }
    lignes = []
    for nominee in category.nominees.all():
        votes = compteur.get(nominee.id, 0)
        pourcentage = round(votes * 100 / total, 1) if total else 0.0
        lignes.append({"nominee": nominee, "votes": votes, "pourcentage": pourcentage})
    lignes.sort(key=lambda l: (-l["votes"], l["nominee"].position))
    return total, lignes
