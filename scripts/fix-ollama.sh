#!/usr/bin/env bash
# Repairs the Ollama system service on this PC (it could not create /usr/share/ollama/.ollama)
# and moves the models you already downloaded into it, so nothing is downloaded again.
#
#   sudo bash scripts/fix-ollama.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run it with sudo:  sudo bash $0"
  exit 1
fi

OWNER="${SUDO_USER:-}"
if [ -z "$OWNER" ]; then
  echo "Run it with sudo from your normal user account (not as root directly)."
  exit 1
fi
OWNER_HOME="$(getent passwd "$OWNER" | cut -d: -f6)"
SRC="$OWNER_HOME/.ollama/models"
DST_HOME=/usr/share/ollama
DST="$DST_HOME/.ollama/models"

echo "1/4 Stopping Ollama (the service and a manually started 'ollama serve')"
systemctl stop ollama 2>/dev/null || true
pkill -u "$OWNER" -x ollama 2>/dev/null || true
sleep 1

echo "2/4 Moving downloaded models: $SRC -> $DST"
mkdir -p "$DST_HOME/.ollama"
if [ -d "$SRC" ] && [ ! -e "$DST" ]; then
  mv "$SRC" "$DST"            # same disk, so this is instant and needs no extra space
elif [ -d "$SRC" ]; then
  echo "    $DST already exists, leaving $SRC where it is"
fi

echo "3/4 Fixing ownership"
chown -R ollama:ollama "$DST_HOME"

echo "4/4 Starting the service (it will also start automatically after a reboot)"
systemctl enable --now ollama
for _ in $(seq 1 20); do
  if curl -s -m 1 localhost:11434/api/version >/dev/null; then break; fi
  sleep 0.5
done
if curl -s -m 2 localhost:11434/api/version >/dev/null; then
  echo "Ollama is running. Models:"
  sudo -u ollama env HOME="$DST_HOME" ollama list || true
else
  echo "Ollama did not start. See: journalctl -u ollama -n 20"
  exit 1
fi
