#!/usr/bin/env bash
# Repairs the Ollama system service on this PC (it could not create /usr/share/ollama/.ollama)
# and moves the models you already downloaded into it, so nothing is downloaded again.
# It also turns off llama.cpp's prompt cache in the service: by default it can take up to 8 GB of RAM,
# never helps qwen3.5 models, and once filled all memory and froze the PC. Safe to run again.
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

echo "1/5 Stopping Ollama (the service and a manually started 'ollama serve')"
systemctl stop ollama 2>/dev/null || true
pkill -u "$OWNER" -x ollama 2>/dev/null || true
sleep 1

echo "2/5 Moving downloaded models: $SRC -> $DST"
mkdir -p "$DST_HOME/.ollama"
if [ -d "$SRC" ] && [ ! -e "$DST" ]; then
  mv "$SRC" "$DST"            # same disk, so this is instant and needs no extra space
elif [ -d "$SRC" ]; then
  echo "    $DST already exists, leaving $SRC where it is"
fi

echo "3/5 Fixing ownership"
chown -R ollama:ollama "$DST_HOME"

echo "4/5 Turning off the prompt cache that can fill up to 8 GB of RAM"
mkdir -p /etc/systemd/system/ollama.service.d
cat > /etc/systemd/system/ollama.service.d/tollgate-memory.conf <<'CONF'
# Added by Tollgate's scripts/fix-ollama.sh. llama.cpp keeps a prompt cache of up to 8 GB in RAM;
# for qwen3.5 models it is never reused, and on a 16 GB PC it filled all memory and froze the system.
[Service]
Environment="LLAMA_ARG_CACHE_RAM=0"
CONF
systemctl daemon-reload

echo "5/5 Starting the service (it will also start automatically after a reboot)"
systemctl enable ollama
systemctl restart ollama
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
