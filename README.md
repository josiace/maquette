# Élite — Site de vote de la promotion

Backend Django 5 pour le vote de la promotion « Élite » (~450 étudiants, cérémonie de gala le jour du vote). Étape 1 : backend, admin et logique de vote.

## Démarrage (local)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser   # administrateur unique
python manage.py seed_demo         # données de démonstration (optionnel)
python manage.py runserver
```

Sans `DATABASE_URL`, une base SQLite locale est créée automatiquement. En production, définir `DATABASE_URL` (Neon) dans l'environnement.

## Tests

```bash
python manage.py test
```

## Production

- `DEBUG=False`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` définis dans l'environnement.
- Gunicorn + whitenoise : `gunicorn elite.wsgi:application`.
- Cookies de session et CSRF en `Secure` / `HttpOnly` automatiquement quand `DEBUG=False`.

## Fonctionnement

- Connexion étudiant : téléphone (+223XXXXXXXX) + code d'accès à 8 caractères (aucun compte Django).
- 5 tentatives ratées par numéro puis blocage de 10 minutes (jamais par IP : derrière un proxy, tous les utilisateurs partagent la même adresse).
- Vote définitif par catégorie ouverte ; `Participation` (preuve) et `Ballot` (bulletin anonyme UUID, sans lien vers l'étudiant ni horodatage) créés dans une transaction.
- Aucun vote après `voting_closes_at`, même si une catégorie est restée « open ».
- Résultats visibles uniquement si la catégorie est « revealed » (ou sondage avec résultats en direct).
- Admin : import CSV d'étudiants (rapport doublons/invalides), génération des codes, bouton WhatsApp `wa.me` par étudiant, actions Ouvrir/Fermer/Révéler par catégorie, `Participation` en lecture seule, `Ballot` absent de l'admin.
- Photos des nominés : stockées sur Cloudinary si `CLOUDINARY_URL` est définie, localement dans `media/` sinon.
- `SITE_URL` : URL publique du site, incluse dans le message WhatsApp (défaut `http://localhost:8000`).
