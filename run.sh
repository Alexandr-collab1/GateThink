#!/usr/bin/env bash
# Start Tollgate from the project folder. First run creates .venv and installs dependencies.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
if [ "$(uname)" = "Linux" ] && command -v ldconfig >/dev/null \
   && ! ldconfig -p 2>/dev/null | grep libxcb-cursor.so.0 >/dev/null; then   # no -q: it breaks the pipe under pipefail
  echo "Tollgate needs the system library libxcb-cursor0 (required by Qt for windows on X11)."
  echo "Install it with:  sudo apt install libxcb-cursor0"
  exit 1
fi
exec .venv/bin/python -m tollgate "$@"
