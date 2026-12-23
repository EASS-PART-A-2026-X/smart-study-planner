#!/bin/sh
# Starts the API in the container; PORT is chosen by a host such as Railway.
set -e

# Docker Compose starts this as appuser. Railway mounts its volume as root, so
# there it starts as root (RAILWAY_RUN_UID=0): hand the data folder to appuser,
# then start again without root's rights.
if [ "$(id -u)" = 0 ]; then
    chown -R appuser /app/data
    export HOME=/home/appuser
    exec setpriv --reuid=appuser --regid=appuser --init-groups --no-new-privs sh "$0"
fi

exec fastapi run app/main.py --host 0.0.0.0 --port "${PORT:-8000}"
