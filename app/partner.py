"""Scene partner: get a script's lines ready for a computer voice.

The browser does the speaking, with a voice that is already on the device. Claude is used once per script, to write
each line the way the voice should say it (Hinglish in Devanagari) and, for a PDF, to list the lines in order.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

from . import analysis, claude, db

MAX_LINES = 300
MAX_PAGES = 15
TOO_LONG = "This script is too long to rehearse in one go. Add just the scene you're working on as its own script."
FIRST = "Reading the script"
STAGES = {"voices": "Finding who speaks", "lines": "Learning the lines"}


class Voice(BaseModel):
    name: str
    sounds: Literal["woman", "man", "child", "unclear"]


class Said(BaseModel):
    at: int = Field(description="Number of the dialogue block")
    say: str


class Spoken(BaseModel):
    """For a script the app has already split into blocks."""

    language: Literal["hi", "en"]
    voices: list[Voice]
    lines: list[Said]


class Line(BaseModel):
    kind: Literal["heading", "action", "aside", "speech"]
    speaker: str = Field(description="Who says it. Empty unless kind is speech")
    text: str = Field(description="Exactly as written in the script")
    say: str = Field(description="Only for speech, otherwise empty")


class Listed(BaseModel):
    """For a PDF, or text whose lines the app couldn't tell apart."""

    language: Literal["hi", "en"]
    voices: list[Voice]
    lines: list[Line]


def bare(name: str) -> str:
    """SUDHA (O.S.): -> SUDHA"""
    return re.sub(r"\s*\([^)]*\)\s*", " ", name).strip().rstrip(":").strip().upper()


def is_split(script: dict) -> bool:
    return any(b["type"] == "dialogue" for b in script["blocks"])


def too_long(script: dict) -> bool:
    if is_split(script):
        return sum(b["type"] == "dialogue" for b in script["blocks"]) > MAX_LINES
    return script["pages"] > MAX_PAGES or len(script["blocks"]) > MAX_LINES * 2


def lines_from(blocks: list[dict], say: dict[int, str]) -> list[dict]:
    """The script's own words, never Claude's copy of them, with how to say each line beside them."""
    kinds = {"scene": "heading", "parenthetical": "aside", "dialogue": "speech"}
    lines, speaker = [], ""
    for n, block in enumerate(blocks, 1):
        if block["type"] == "character":
            speaker = bare(block["text"])
            continue
        kind = kinds.get(block["type"], "action")
        spoken = say.get(n) or re.sub(r"\([^)]*\)", " ", block["text"]).strip()
        if kind == "speech" and not speaker:
            kind = "action"
        speech = kind == "speech"
        lines.append({"kind": kind, "speaker": speaker if speech else "", "text": block["text"], "say": spoken if speech else ""})
    return lines


async def run(partner_id: str):
    """Background job: fill in a partner row, whatever happens."""
    script = db.get("scripts", db.get("partners", partner_id)["script_id"])
    split = is_split(script)
    ask = (
        "Give `say` for every dialogue block, using the number in front of it as `at`. If the script is in English, "
        "list only the blocks that must be read differently from how they are written."
        if split else
        "List everything in the script in order: headings, action, asides such as (laughs), and speech. "
        "Copy `text` exactly. Leave out page numbers, headers, title pages and marks such as (MORE)."
    )
    try:
        result, usage = await claude.ask(
            "partner_lines.md", [analysis.source(script), {"type": "text", "text": ask}],
            Spoken if split else Listed, STAGES, FIRST, effort="low",
            on_stage=lambda stage: db.update("partners", partner_id, stage=stage),
        )
        if split:
            lines = lines_from(script["blocks"], {line.at: line.say for line in result.lines})
        else:
            lines = [line.model_dump() | {"speaker": bare(line.speaker)} for line in result.lines]
        if not any(line["kind"] == "speech" for line in lines):
            raise claude.ClaudeError("There are no spoken lines in this script to rehearse.")
        sounds = {bare(v.name): v.sounds for v in result.voices}
        names = dict.fromkeys(line["speaker"] for line in lines if line["kind"] == "speech")
        voices = [{"name": name, "sounds": sounds.get(name, "unclear")} for name in names]
        db.finish("partners", partner_id, {"language": result.language, "voices": voices, "lines": lines}, usage)
    except Exception as exc:
        db.fail("partners", partner_id, exc)
