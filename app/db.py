"""SQLite storage. Everything lives in data/ next to the app."""

import json
import logging
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("COACTOR_DATA", Path(__file__).resolve().parent.parent / "data"))
UPLOADS = DATA / "uploads"

SCHEMA = """
CREATE TABLE IF NOT EXISTS scripts (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, filename TEXT NOT NULL, kind TEXT NOT NULL,
    blocks TEXT NOT NULL, characters TEXT NOT NULL, pages INTEGER NOT NULL,
    is_sample INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS breakdowns (
    id TEXT PRIMARY KEY, script_id TEXT NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    role TEXT NOT NULL, language TEXT NOT NULL, notes TEXT NOT NULL,
    status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, checked TEXT NOT NULL DEFAULT '[]',
    input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
-- Other ways to see a scene. `lens` is "readings" or a teacher from views.py; each breakdown has at most one of each.
CREATE TABLE IF NOT EXISTS views (
    id TEXT PRIMARY KEY, breakdown_id TEXT NOT NULL REFERENCES breakdowns(id) ON DELETE CASCADE,
    lens TEXT NOT NULL,
    status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, UNIQUE (breakdown_id, lens)
);
-- A script's lines, ready for the scene partner's voice. One for each script.
CREATE TABLE IF NOT EXISTS partners (
    id TEXT PRIMARY KEY, script_id TEXT NOT NULL UNIQUE REFERENCES scripts(id) ON DELETE CASCADE,
    status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
-- The character interview for a breakdown's role. `result` is the story gathered from the answers; `status` is about that story.
CREATE TABLE IF NOT EXISTS interviews (
    id TEXT PRIMARY KEY, breakdown_id TEXT NOT NULL UNIQUE REFERENCES breakdowns(id) ON DELETE CASCADE,
    language TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open', stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
-- `result` is the question. `answer` is the actor's; `outcome` is empty until they answer, or ask for something smaller, or leave it for later.
CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY, interview_id TEXT NOT NULL REFERENCES interviews(id) ON DELETE CASCADE,
    answer TEXT NOT NULL DEFAULT '', outcome TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
-- Actioning for a breakdown's role. `thoughts` is the actor's: their lines divided up, with a verb for each. `result` is the coach's notes on them.
CREATE TABLE IF NOT EXISTS actions (
    id TEXT PRIMARY KEY, breakdown_id TEXT NOT NULL UNIQUE REFERENCES breakdowns(id) ON DELETE CASCADE,
    speaker TEXT NOT NULL, want TEXT NOT NULL DEFAULT '', thoughts TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open', stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
-- Everything the writer has written. `kind` is monologue or scene; the table is older than scenes, hence its name.
CREATE TABLE IF NOT EXISTS monologues (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, brief TEXT NOT NULL,
    reference TEXT NOT NULL, created_at TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'monologue'
);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, monologue_id TEXT NOT NULL REFERENCES monologues(id) ON DELETE CASCADE,
    parent_id TEXT, request TEXT NOT NULL,
    status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    result TEXT, input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

JSON_COLUMNS = {"blocks", "characters", "result", "checked", "brief", "reference", "thoughts"}

log = logging.getLogger("coactor")


@contextmanager
def connect():
    con = sqlite3.connect(DATA / "coactor.db")
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)
        if "kind" not in [column["name"] for column in con.execute("PRAGMA table_info(monologues)")]:
            con.execute("ALTER TABLE monologues ADD COLUMN kind TEXT NOT NULL DEFAULT 'monologue'")
        # Work that was running when the app stopped will never finish.
        for table in ("breakdowns", "views", "partners", "interviews", "questions", "actions", "drafts"):
            con.execute(
                f"UPDATE {table} SET status='failed', error=? WHERE status='running'",
                ("The app was closed before this finished. Run it again.",),
            )


def _row(row) -> dict | None:
    if row is None:
        return None
    return {
        k: json.loads(row[k]) if k in JSON_COLUMNS and row[k] is not None else row[k]
        for k in row.keys()
    }


def insert(table: str, **values) -> str:
    values = {"id": uuid.uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(), **values}
    values = {k: json.dumps(v, ensure_ascii=False) if k in JSON_COLUMNS else v for k, v in values.items()}
    with connect() as con:
        con.execute(
            f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
            list(values.values()),
        )
    return values["id"]


def update(table: str, row_id: str, **values):
    values = {k: json.dumps(v, ensure_ascii=False) if k in JSON_COLUMNS else v for k, v in values.items()}
    with connect() as con:
        con.execute(
            f"UPDATE {table} SET {', '.join(f'{k}=?' for k in values)} WHERE id=?",
            [*values.values(), row_id],
        )


def get(table: str, row_id: str) -> dict | None:
    with connect() as con:
        return _row(con.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone())


def children(table: str, parent: str, parent_id: str) -> list[dict]:
    """Rows that belong to another row, newest first."""
    with connect() as con:
        rows = con.execute(
            f"SELECT * FROM {table} WHERE {parent}=? ORDER BY created_at DESC", (parent_id,)
        ).fetchall()
    return [_row(r) for r in rows]


def finish(table: str, row_id: str, result: dict, usage):
    update(
        table, row_id, status="done", stage="", result=result,
        input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0),
    )


def fail(table: str, row_id: str, exc: Exception):
    from .claude import ClaudeError

    if isinstance(exc, ClaudeError):
        message = str(exc)
    else:
        log.error("%s %s failed", table, row_id, exc_info=exc)
        message = "Something went wrong inside the app. The details are in the terminal window."
    update(table, row_id, status="failed", error=message)


def scripts() -> list[dict]:
    with connect() as con:
        rows = con.execute(
            """SELECT s.id, s.title, s.filename, s.kind, s.characters, s.pages, s.is_sample, s.created_at,
                      (SELECT COUNT(*) FROM breakdowns b WHERE b.script_id=s.id AND b.status='done') AS breakdowns
               FROM scripts s ORDER BY s.created_at DESC"""
        ).fetchall()
    return [_row(r) for r in rows]


def pieces(kind: str) -> list[dict]:
    """Monologues or scenes, newest first."""
    with connect() as con:
        rows = con.execute(
            """SELECT m.id, m.title, m.brief, m.created_at,
                      (SELECT COUNT(*) FROM drafts d WHERE d.monologue_id=m.id AND d.status='done') AS drafts
               FROM monologues m WHERE m.kind=? ORDER BY m.created_at DESC""",
            (kind,),
        ).fetchall()
    return [_row(r) for r in rows]


def delete(table: str, row_id: str):
    """Delete a row, whatever belongs to it, and its uploaded file."""
    with connect() as con:
        con.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))
    for path in UPLOADS.glob(f"{row_id}.*"):
        path.unlink()


def meta(key: str) -> str | None:
    with connect() as con:
        row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(key: str, value: str):
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
