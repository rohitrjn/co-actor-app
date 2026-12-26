"""Run the whole app against the stand-in for Claude, with its own throwaway data.

    .venv/bin/python tests/run_with_fake.py     then open http://127.0.0.1:8011
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["COACTOR_DATA"] = tempfile.mkdtemp(prefix="coactor-fake-")
os.environ["TMPDIR"] = tempfile.mkdtemp(prefix="coactor-fake-claude-")
(Path(os.environ["TMPDIR"]) / "delay").write_text("0.12")
os.environ["COACTOR_CLAUDE"] = str(ROOT / "tests/fake_claude.py")

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="127.0.0.1", port=8011)
