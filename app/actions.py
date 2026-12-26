"""Actioning: one playable verb for each thought the actor speaks, chosen by the actor.

The app divides the lines into thoughts and gives them back to be changed. Claude only looks at verbs the actor has
already chosen, and questions them. It never picks one.
"""

import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from . import analysis, claude, db, partner

FIRST = "Reading your verbs"
STAGES = {"notes": "Trying each one on the other person", "pattern": "Looking at them one after another", "opposite": "Choosing something to try"}
AT_ONCE = 40  # verbs looked at in one go
ENDS = re.compile(r"(?<=[.?!।…])\s+")


class Note(BaseModel):
    n: int = Field(description="The number of the thought")
    verdict: Literal["plays", "sharpen", "not_yet"]
    note: str
    question: str = Field(description="Empty if the verb plays")
    body: str = Field(description="Something to try with the body. Empty if the verdict is not_yet")


class Opposite(BaseModel):
    n: int
    how: str


class Review(BaseModel):
    notes: list[Note]
    pattern: str
    opposite: Opposite


def cues(script: dict) -> list[dict] | None:
    """The script line by line. None when it's a PDF whose lines nobody has listed yet."""
    if partner.is_split(script):
        lines = partner.lines_from(script["blocks"], {})
        numbers = [n for n, b in enumerate(script["blocks"], 1) if b["type"] != "character"]
        return [{"kind": c["kind"], "speaker": c["speaker"], "text": c["text"], "at": at} for c, at in zip(lines, numbers, strict=True)]
    listed = next((p for p in db.children("partners", "script_id", script["id"]) if p["status"] == "done"), None)
    return listed and [{"kind": c["kind"], "speaker": c["speaker"], "text": c["text"], "at": None} for c in listed["result"]["lines"]]


def speakers(lines: list[dict]) -> list[str]:
    return list(dict.fromkeys(c["speaker"] for c in lines if c["kind"] == "speech"))


def part_of(role: str, names: list[str]) -> str:
    """Which speaker the breakdown's role is. Empty if that isn't clear."""
    role = partner.bare(role)
    if role in names:
        return role
    close = [n for n in names if set(n.split()) & set(role.split())]
    return close[0] if len(close) == 1 else ""


def thoughts(lines: list[dict], mine: str) -> list[dict]:
    """A first division of the actor's lines: a new thought at the end of each sentence. The actor can redraw it."""
    found, others = [], [n for n in speakers(lines) if n != mine]
    to = others[0] if others else ""
    for i, cue in enumerate(lines):
        if cue["kind"] != "speech":
            continue
        if cue["speaker"] != mine:
            to = cue["speaker"]
            continue
        found += [{"id": uuid.uuid4().hex[:8], "line": i, "text": text, "to": to, "verb": ""} for text in ENDS.split(cue["text"].strip()) if text]
    return found


def fresh(row: dict) -> list[int]:
    """Places of the thoughts whose verb hasn't been looked at yet."""
    seen = (row["result"] or {}).get("notes", {})
    return [i for i, t in enumerate(row["thoughts"]) if t["verb"] and seen.get(t["id"], {}).get("verb") != t["verb"]]


def build(row: dict, look_at: list[int]) -> list[dict]:
    breakdown = db.get("breakdowns", row["breakdown_id"])
    script = db.get("scripts", breakdown["script_id"])
    result = breakdown["result"]
    known = {k: result[k] for k in ("one_liner", "circumstances", "characters", "beats")}
    ask = [
        f"The script's title is: {script['title']}",
        f"I am playing: {row['speaker']}",
        f"Write your notes in {claude.LANGUAGES[breakdown['language']]}.",
        f"A teacher's breakdown of the scene:\n<breakdown>\n{json.dumps(known, ensure_ascii=False)}\n</breakdown>",
    ]
    interview = next(iter(db.children("interviews", "breakdown_id", breakdown["id"])), None)
    if interview and interview["result"]:
        ask.append(f"The story I made up for my character:\n<my_story>\n{interview['result']['story']}\n</my_story>")
    ask.append(f"What I want from them in this scene: {row['want'] or '(I have not decided yet)'}")
    listed = "\n".join(f"{n}. \"{t['text']}\" -> to {t['to'] or 'the listener'}: {t['verb'] or '(no verb yet)'}" for n, t in enumerate(row["thoughts"], 1))
    ask.append(f"My thoughts and the verb I chose for each:\n<verbs>\n{listed}\n</verbs>")
    ask.append(f"Give a note for each of these numbers: {', '.join(str(i + 1) for i in look_at)}.")
    return [analysis.source(script), {"type": "text", "text": "\n\n".join(ask)}]


async def run(actions_id: str):
    """Background job: look at the verbs that are new or changed, whatever happens."""
    try:
        row = db.get("actions", actions_id)
        look_at = fresh(row)[:AT_ONCE]
        result, usage = await claude.ask(
            "actioning.md", build(row, look_at), Review, STAGES, FIRST, effort="low",
            on_stage=lambda stage: db.update("actions", actions_id, stage=stage),
        )
        old = (row["result"] or {}).get("notes", {})
        wanted = {i + 1: row["thoughts"][i] for i in look_at}
        new = {wanted[x.n]["id"]: x.model_dump(exclude={"n"}) | {"verb": wanted[x.n]["verb"]} for x in result.notes if x.n in wanted}
        ids = {t["id"] for t in row["thoughts"]}
        place = result.opposite.n - 1
        opposite = {"id": row["thoughts"][place]["id"], "how": result.opposite.how} if 0 <= place < len(row["thoughts"]) else None
        notes = {k: v for k, v in (old | new).items() if k in ids}
        db.finish("actions", actions_id, {"notes": notes, "pattern": result.pattern, "opposite": opposite}, usage)
    except Exception as exc:
        db.fail("actions", actions_id, exc)
