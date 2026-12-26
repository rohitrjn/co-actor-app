"""Everything that asks Claude goes through here, using Claude Code on this Mac and the owner's own Claude plan.

This is for one person's own use. Anthropic doesn't allow an app to run other people's requests through a
personal plan, so before Co-actor is offered to anyone else this file has to move to the Claude API.
"""

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from pydantic import ValidationError

from . import db

log = logging.getLogger("coactor")

MODEL = "claude-opus-5-6"
EFFORT = "medium"  # low, medium, high, xhigh or max: more effort uses more of your plan and takes longer
TIME_LIMIT = 15 * 60
PROMPTS = Path(__file__).parent / "prompts"

LANGUAGES = {
    "english": "English",
    "hinglish": "Hinglish: natural spoken Hindi mixed with English, written in Roman letters",
    "hindi": "Hindi, written in Devanagari",
}

NOT_CONNECTED = "Co-actor isn't connected to your Claude plan yet. Follow the steps under Connect to Claude, then try again."


class ClaudeError(Exception):
    """The work can't be completed; the message is shown to the actor as is."""


# ---------- Claude Code on this Mac ----------


def program() -> str | None:
    """Where Claude Code is. A double-clicked app has a short PATH, so the usual places are checked too."""
    places = [os.environ.get("COACTOR_CLAUDE"), shutil.which("claude"), Path.home() / ".local/bin/claude", "/opt/homebrew/bin/claude"]
    return next((str(p) for p in places if p and os.access(p, os.X_OK)), None)


def clean_env() -> dict:
    """Only what Claude Code needs. API keys are left out on purpose: they would be billed instead of the plan."""
    keep = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR") if k in os.environ}
    return keep | {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "40000"}


_connected_until = 0.0


def connected() -> bool:
    """True when Claude Code is signed in to a Claude plan. A Console sign-in doesn't count: it is billed by use."""
    global _connected_until
    if time.monotonic() < _connected_until:
        return True
    if not (claude := program()):
        return False
    try:
        out = subprocess.run([claude, "auth", "status", "--json"], capture_output=True, env=clean_env(), timeout=20, stdin=subprocess.DEVNULL)
        status = json.loads(out.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    if status.get("loggedIn") and status.get("authMethod") == "claude.ai":
        _connected_until = time.monotonic() + 30
        return True
    return False


def forget_connection():
    global _connected_until
    _connected_until = 0.0


async def need_connection():
    if not await asyncio.to_thread(connected):
        raise ClaudeError(NOT_CONNECTED)


def explain(result: dict) -> str:
    """Turn what Claude Code reports into a sentence an actor can act on."""
    said = str(result.get("result") or "")
    status, low = result.get("api_error_status"), said.lower()
    if "limit" in low and ("reached" in low or "hit your" in low or "resets" in low):
        return f"You've used up your Claude plan's limit for now. Claude says: {said}"
    if status in (401, 403) or "/login" in low or "credit balance" in low:
        forget_connection()
        return NOT_CONNECTED
    if status == 429:
        return "Claude is getting too many requests right now. Wait a minute and run it again."
    if result.get("stop_reason") == "refusal":
        return "Claude declined this one. Try a different scene, or describe it another way."
    if status and status >= 500:
        return "Claude had a problem on its side. Run it again in a minute."
    if "output token" in low or result.get("stop_reason") == "max_tokens":
        return "This is too long to do in one go. Try a shorter piece."
    if status is None and ("connect" in low or "network" in low):
        return "Couldn't reach Claude. Check your internet connection and run it again."
    return f"Claude couldn't do this. It said: {said[:300]}" if said else "This came back incomplete. Run it again."


async def talk(prompt: str, content: list[dict], schema: dict, *, tools: str = "", effort: str = EFFORT, on_event=lambda event: None) -> dict:
    """One question, one structured answer. Claude Code gets no access to files or commands on this Mac."""
    await need_connection()
    room = db.DATA / "claude"  # an empty folder, so nothing else on the Mac is picked up as context
    room.mkdir(parents=True, exist_ok=True)
    args = [
        program(), "-p", "--model", MODEL, "--effort", effort, "--system-prompt", (PROMPTS / prompt).read_text(encoding="utf-8"),
        "--json-schema", json.dumps(schema), "--tools", tools, "--setting-sources", "", "--strict-mcp-config",
        "--disable-slash-commands", "--no-session-persistence", "--input-format", "stream-json",
        "--output-format", "stream-json", "--verbose", "--include-partial-messages",
    ]
    if tools:
        args += ["--allowedTools", tools]
    question = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
    process = await asyncio.create_subprocess_exec(
        *args, cwd=room, env=clean_env(), limit=64 * 1024 * 1024,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    errors = asyncio.create_task(process.stderr.read())
    result = None
    try:
        async with asyncio.timeout(TIME_LIMIT):
            try:
                process.stdin.write(question.encode())
                await process.stdin.drain()
                process.stdin.close()
            except ConnectionError:
                pass  # it stopped early; what it printed says why
            async for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "result":
                    result = event
                else:
                    on_event(event)
            await process.wait()
    except TimeoutError as exc:
        raise ClaudeError("This took too long, so it was stopped. Try again, or try a shorter piece.") from exc
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        said = (await errors).decode(errors="replace").strip()
    if result is None:
        log.error("Claude Code stopped without an answer: %s", said[-2000:])
        raise ClaudeError("Claude Code stopped without an answer. Follow the steps under Connect to Claude, starting with the update, then try again.")
    if result.get("is_error") or not result.get("structured_output"):
        log.error("Claude Code reported: %s", {k: result.get(k) for k in ("subtype", "api_error_status", "stop_reason", "result")})
        raise ClaudeError(explain(result))
    return result


# ---------- What the app asks for ----------


def pdf_block(path: Path) -> dict:
    data = base64.standard_b64encode(path.read_bytes()).decode()
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}


def stage_of(partial_json: str, stages: dict[str, str], first: str) -> str:
    """The latest part of the answer that has started to arrive."""
    current = first
    for key, label in stages.items():
        if f'"{key}":' in partial_json.replace('" :', '":'):
            current = label
    return current


def tidy(value):
    """Now and then an answer arrives escaped twice, so \\" and \\n would show up as marks on the page."""
    if isinstance(value, str):
        return value.replace("\\n", "\n").replace('\\"', '"')
    if isinstance(value, list):
        return [tidy(v) for v in value]
    return {k: tidy(v) for k, v in value.items()} if isinstance(value, dict) else value


def before(partial_json: str, key: str) -> dict | None:
    """The finished parts of an answer that is still arriving, once it has reached `key`."""
    found = re.search(rf',\s*"{key}"\s*:', partial_json)
    try:
        return tidy(json.loads(partial_json[: found.start()] + "}")) if found else None
    except ValueError:
        return None


async def ask(prompt: str, content: list[dict], schema, stages: dict, first: str, on_stage, effort: str = EFFORT, early=None):
    """Get one structured answer. Returns (schema instance, usage) or raises ClaudeError.

    `early` is (key, function): the function gets everything that comes before `key` as soon as it is there.
    """
    so_far, stage = "", ""

    def follow(event: dict):
        nonlocal so_far, stage, early
        delta = event.get("event", {}).get("delta", {}) if event.get("type") == "stream_event" else {}
        if piece := delta.get("partial_json"):
            so_far += piece
            if (now := stage_of(so_far, stages, first)) != stage:
                stage = now
                on_stage(stage)
            if early and (part := before(so_far, early[0])):
                early[1](part)
                early = None

    result = await talk(prompt, content, schema.model_json_schema(), effort=effort, on_event=follow)
    try:
        return schema.model_validate(tidy(result["structured_output"])), result.get("usage") or {}
    except ValidationError as exc:
        raise ClaudeError("This came back incomplete. Run it again.") from exc


LOOKED_UP = {
    "type": "object", "additionalProperties": False, "required": ["notes", "sources"],
    "properties": {
        "notes": {"type": "string"},
        "sources": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "url"],
            "properties": {"title": {"type": "string"}, "url": {"type": "string"}},
        }},
    },
}


async def look_up(prompt: str, request: str) -> tuple[str, list[dict]]:
    """Search the web. Returns (notes, sources), keeping only sources that really came up in a search."""
    seen = []

    def follow(event: dict):
        if event.get("type") == "user":  # search results come back as tool results
            seen.append(json.dumps(event, ensure_ascii=False))

    result = await talk(prompt, [{"type": "text", "text": request}], LOOKED_UP, tools="WebSearch", effort="low", on_event=follow)
    found, results = result["structured_output"], "\n".join(seen)
    sources = {s["url"]: s for s in found["sources"] if s["url"].startswith(("https://", "http://")) and s["url"] in results}
    return found["notes"].strip(), list(sources.values())
