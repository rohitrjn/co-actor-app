#!/bin/zsh
# Double-click to use Co-actor on your phone too. Phone and Mac must be on the same Wi-Fi.
# Close this window to stop it.
cd "${0:A:h}" || exit 1
if ! .venv/bin/python -c "import segno, uvicorn" 2>/dev/null; then
  echo "Setting up..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "Setup failed. The message above says why."; exit 1; }
fi
export COACTOR_PHONE=1
(sleep 2; open "http://127.0.0.1:8020/?phone") &
# caffeinate keeps the Mac awake while the phone is using it
exec caffeinate -i .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8020 --no-access-log
