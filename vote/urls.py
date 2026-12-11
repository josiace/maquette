"""URL de l'application de vote."""
from django.urls import path

from . import views

app_name = "vote"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("health/", views.sante, name="sante"),
    path("connexion/", views.login, name="login"),
    path("deconnexion/", views.logout, name="logout"),
    path("vote/", views.categorie_courante, name="categorie_courante"),
    path("vote/<int:pk>/", views.voter, name="voter"),
    path("termine/", views.termine, name="termine"),
    path("merci/", views.vote_confirme, name="vote_confirme"),
    path("resultats/<int:pk>/", views.resultats, name="resultats"),
    path("staff/resultats/<int:pk>/", views.resultat_staff, name="resultat_staff"),
    path("gala/", views.gala, name="gala"),
    path("gala/<int:pk>/", views.gala_categorie, name="gala_categorie"),
    path("gala/<int:pk>/data/", views.gala_data, name="gala_data"),
]
