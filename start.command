#!/bin/zsh
# Double-click to start Co-actor. Close this window to stop it.
cd "${0:A:h}" || exit 1
if [ ! -x .venv/bin/uvicorn ]; then
  echo "Setting up for the first time..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "Setup failed. The message above says why."; exit 1; }
fi
(sleep 2; open http://127.0.0.1:8010) &
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
