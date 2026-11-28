#!/bin/sh
# Arranque del contenedor de la API.
#
# Las plataformas montan el disco persistente como root, así que si el contenedor arranca
# como root (caso habitual en Render/Railway) se ajusta el dueño de la carpeta de la BD y
# se baja a `recall` con setpriv: el proceso de la API nunca corre como root.
set -eu

if [ "$(id -u)" = "0" ]; then
    data_dir="$(dirname "${RECALL_DB_PATH:-/data/recall.db}")"
    mkdir -p "$data_dir"
    chown -R recall:recall "$data_dir"
    exec setpriv --reuid=recall --regid=recall --clear-groups "$@"
fi

exec "$@"
