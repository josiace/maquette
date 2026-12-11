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

## Test rapide (aucune variable d'environnement à définir)

```bash
python manage.py migrate
python manage.py seed_demo --votes-fictifs
python manage.py runserver
```

`seed_demo` crée tout : 20 étudiants fictifs, 3 prix + 1 sondage, un superuser de démonstration **admin / elite-demo-2025** (tests uniquement), et avec `--votes-fictifs` il ouvre les catégories, simule les votes, révèle 2 prix et programme la clôture dans 2 h. Ensuite :

- `http://127.0.0.1:8000/` : accueil (votes ouverts, compte à rebours, catégories)
- `/admin/` puis `/gala/` : écran gala (grand affichage des résultats révélés, auto-rafraîchi toutes les 5 s)

## Production

- `DEBUG=False`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` définis dans l'environnement.
- Gunicorn + whitenoise : `gunicorn elite.wsgi:application`.
- Cookies de session et CSRF en `Secure` / `HttpOnly` automatiquement quand `DEBUG=False`.

## Déploiement sur Render — méthode 0 (dashboard manuel)

Création du service à la main dans le dashboard Render, sans blueprint :

1. Pousser ce dépôt sur GitHub (branche `main`).
2. Sur Render : **New + → Web Service**, connecter le dépôt GitHub, remplir les champs ci-dessous.

Champs du dashboard :

- **Name** : `elite-vote` (au choix)
- **Language / Runtime** : `Python 3`
- **Branch** : `main`
- **Region** : au choix (le plus proche, ex. `Frankfurt`)
- **Instance Type** : `Free`
- **Build Command** :

  ```
  pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate
  ```

- **Start Command** :

  ```
  python manage.py ensure_superuser && python manage.py demo_seed && gunicorn elite.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 30
  ```

- **Health Check Path** : `/health/`
- **Auto-Deploy** : `Yes` (déploie automatiquement à chaque push sur `main`)

Variables d'environnement (minimum pour tester) :

| Clé | Valeur |
| --- | --- |
| `PYTHON_VERSION` | `3.12.14` (Render utilise une version par défaut plus récente, non testée ici) |
| `SECRET_KEY` | bouton **Generate value** de Render |
| `DEBUG` | `False` |
| `DEMO_SEED` | `1` (données de démo + admin `admin / elite-demo-2025` créés au démarrage ; retirer pour la vraie promotion) |

Rien d'autre à définir : le domaine `*.onrender.com` est ajouté automatiquement à `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` grâce à la variable `RENDER_EXTERNAL_HOSTNAME` fournie par Render, et la base SQLite du service suffit pour une démo.

Pour la mise en production réelle, ajouter ensuite : `DATABASE_URL` (Neon, avec `?sslmode=require`), `CLOUDINARY_URL` (photos persistantes), `SITE_URL` (`https://<nom-du-service>.onrender.com`, utilisé dans les messages WhatsApp) et `DJANGO_SUPERUSER_USERNAME` / `DJANGO_SUPERUSER_EMAIL` / `DJANGO_SUPERUSER_PASSWORD` (administrateur créé au démarrage, pas de Shell en gratuit).

### Blueprint (alternative)

1. Sur Render : **New + → Blueprint**, choisir le dépôt — le fichier `render.yaml` préconfigure le service (gunicorn, `collectstatic`, `migrate`, health check `/health/`).
2. Renseigner les variables demandées :
   - `DATABASE_URL` : chaîne Neon avec `?sslmode=require`
   - `CLOUDINARY_URL` : `cloudinary://<key>:<secret>@<cloud>` (obligatoire en prod, sinon les photos ne survivront pas au disque éphémère)
   - `SITE_URL` : `https://<nom-du-service>.onrender.com` (utilisé dans les messages WhatsApp)
   - `SECRET_KEY` : générée automatiquement par le blueprint
3. Le domaine `*.onrender.com` est ajouté automatiquement à `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` via la variable `RENDER_EXTERNAL_HOSTNAME` fournie par Render (rendre inutile toute config pour un domaine personnalisé : définir `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` explicitement).
4. Administrateur (pas de Shell en plan gratuit) : ajouter 3 variables d'environnement dans le dashboard — `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` — puis redéployer. La commande `ensure_superuser`, exécutée au démarrage, crée le compte (idempotent : jamais écrasé ni dupliqué ensuite).

### Spécificités du plan gratuit Render

- Le service **s'endort après ~15 min d'inactivité** : la première visite après une pause met ~1 min (démarrage à froid). Le jour du vote, ouvrez et gardez une page ouverte (par exemple l'écran `/gala/` ou l'accueil actualisée) pour maintenir le service éveillé.
- **512 Mo de RAM** : gunicorn est configuré avec 1 worker + 4 threads (largement suffisant pour ~450 étudiants qui votent à tour de rôle).
- Le disque est **éphémère** : `CLOUDINARY_URL` reste obligatoire pour les photos ; la base doit être Neon (`DATABASE_URL`), jamais SQLite.
- Neon (gratuit) met aussi sa base en veille après ~5 min : la première requête après une pause peut prendre 1-2 s de plus, c'est normal.

## Fonctionnement

- Connexion étudiant : téléphone (+223XXXXXXXX) + code d'accès à 8 caractères (aucun compte Django).
- 5 tentatives ratées par numéro puis blocage de 10 minutes (jamais par IP : derrière un proxy, tous les utilisateurs partagent la même adresse).
- Vote définitif par catégorie ouverte ; `Participation` (preuve) et `Ballot` (bulletin anonyme UUID, sans lien vers l'étudiant ni horodatage) créés dans une transaction.
- Aucun vote après `voting_closes_at`, même si une catégorie est restée « open ».
- Résultats visibles uniquement si la catégorie est « revealed » (ou sondage avec résultats en direct).
- Admin : import CSV d'étudiants (rapport doublons/invalides), génération des codes, bouton WhatsApp `wa.me` par étudiant, actions Ouvrir/Fermer/Révéler par catégorie, `Participation` en lecture seule, `Ballot` absent de l'admin.
- Photos des nominés : stockées sur Cloudinary si `CLOUDINARY_URL` est définie, localement dans `media/` sinon.
- `SITE_URL` : URL publique du site, incluse dans le message WhatsApp (défaut `http://localhost:8000`).
