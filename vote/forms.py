"""Formulaires de l'application de vote."""
from django import forms

from . import services
from .models import Nominee, Student


class LoginForm(forms.Form):
    """Connexion d'un étudiant : téléphone + code d'accès."""

    phone = forms.CharField(
        label="Téléphone",
        max_length=20,
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
    )
    access_code = forms.CharField(
        label="Code d'accès",
        max_length=8,
        widget=forms.TextInput(
            attrs={"inputmode": "text", "autocomplete": "off", "autocapitalize": "characters"}
        ),
    )

    def clean_phone(self):
        numero = services.normaliser_telephone(self.cleaned_data["phone"])
        if not numero:
            raise forms.ValidationError(
                "Numéro invalide. Saisissez un numéro malien à 8 chiffres."
            )
        return numero

    def clean_access_code(self):
        # Tolérant aux espaces et minuscules saisies par l'étudiant.
        return self.cleaned_data["access_code"].strip().upper()


class VoteForm(forms.Form):
    """Choix du nominé dans une catégorie ouverte."""

    nominee = forms.ModelChoiceField(
        label="Votre choix",
        queryset=Nominee.objects.none(),
        widget=forms.RadioSelect,
    )

    def __init__(self, category, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.category_id = category.id
        # Uniquement les nominés de cette catégorie (double garde-fou côté serveur).
        self.fields["nominee"].queryset = category.nominees.all()

    def clean_nominee(self):
        nominee = self.cleaned_data["nominee"]
        if nominee.category_id != self.category_id:
            raise forms.ValidationError("Ce nominé n'appartient pas à cette catégorie.")
        return nominee
