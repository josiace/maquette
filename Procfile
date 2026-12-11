web: python manage.py ensure_superuser && python manage.py demo_seed && gunicorn elite.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 30
