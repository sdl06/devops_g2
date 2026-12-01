#!/bin/sh
set -e

python wait_for_db.py
flask --app split_app db upgrade
exec gunicorn --bind 0.0.0.0:8001 --access-logfile - \
    --access-logformat 'service=split method=%(m)s path=%(U)s status=%(s)s duration_ms=%(M)s' \
    wsgi:app
