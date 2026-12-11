#!/bin/sh
# Prepara o banco e sobe o servidor de desenvolvimento.
set -e

echo "Aplicando migrations..."
python manage.py migrate --noinput

# cria o admin a partir de DJANGO_SUPERUSER_* (ignora se já existir)
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput 2>/dev/null || true
fi

exec python manage.py runserver 0.0.0.0:8000
