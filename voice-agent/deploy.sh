#!/bin/bash
# Uploads the voice agent to LiveKit's server: ./deploy.sh
# Only the files and the one secret named here leave this computer. Never the rest of .env, call logs or patient data.
set -euo pipefail
cd "$(dirname "$0")"

value() { grep -m1 "^$1=" .env | cut -d= -f2- | tr -d "\"'"; }
export LIVEKIT_URL="$(value LIVEKIT_URL)" LIVEKIT_API_KEY="$(value LIVEKIT_API_KEY)" LIVEKIT_API_SECRET="$(value LIVEKIT_API_SECRET)"
export LIVEKIT_LEGACY_AUTH=1  # with our project's key, without signing in

umask 077
box="$(mktemp -d)"
trap 'rm -rf "$box"' EXIT
mkdir "$box/app"
echo "GOOGLE_API_KEY=$(value GOOGLE_API_KEY)" > "$box/secrets"
cp -R Dockerfile .dockerignore pyproject.toml uv.lock README.md src sounds "$box/app"
here="$PWD"
cd "$box/app"  # from a folder without .env: lk uploads the whole .env as secrets when it finds one
if [ -f "$here/livekit.toml" ]; then
  cp "$here/livekit.toml" .
  for try in 1 2 3 4 5 6; do  # on bad internet it often cannot even connect. What fails later than that is not tried again
    began=$SECONDS
    lk --yes agent deploy --no-default-attributes --secrets-file "$box/secrets" . && exit
    [ $((SECONDS - began)) -gt 90 ] && exit 1
    echo "No connection yet ($try of 6). Trying again."
    sleep 3
  done
  exit 1
else  # the first time. us-east: Google does not allow its free key to be used from Europe
  lk --yes agent create --region us-east --no-default-attributes --secrets-file "$box/secrets" .
  cp livekit.toml "$here"
fi
