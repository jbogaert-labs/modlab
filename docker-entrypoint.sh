#!/bin/sh
# Start als root alleen om de datamap bruikbaar te maken voor gebruiker app (10001), daarna zonder root verder.
# Nodig bij een bind-mount die Docker als root aanmaakt (bv. ./data na `git clone` + `docker compose up -d --build`).
set -eu
DATA="${MODLAB_DATA:-/data}"
APP_UID=10001
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA"
  if ! setpriv --reuid="$APP_UID" --regid="$APP_UID" --clear-groups test -w "$DATA"; then
    echo "modlab: $DATA is not writable for uid $APP_UID, fixing ownership (chown -R)" >&2
    chown -R "$APP_UID:$APP_UID" "$DATA"
  fi
  # login files that `docker compose exec` once made as root: ModLab cannot read them, so nobody could sign in
  if [ -d "$DATA/auth" ]; then find "$DATA/auth" -maxdepth 1 -user 0 -exec chown -h "$APP_UID:$APP_UID" {} +; fi
  # Docker-socket gekoppeld (compose.update.yaml / compose.unreal.yaml): de groep van de socket meegeven, zodat
  # app zonder root de Docker-API kan gebruiken (zelfupdate, Unreal-container). Anders geen extra groepen.
  GROUPS_OPT="--clear-groups"
  SOCK="${MODLAB_DOCKER_SOCK:-}"
  if [ -n "$SOCK" ] && [ -S "$SOCK" ]; then
    SOCK_GID="$(stat -c %g "$SOCK")"
    if [ "$SOCK_GID" != "0" ]; then GROUPS_OPT="--groups=$SOCK_GID"; else GROUPS_OPT="--groups=0"; fi
  fi
  HOME=/home/app exec setpriv --reuid="$APP_UID" --regid="$APP_UID" "$GROUPS_OPT" "$@"
fi
exec "$@"
