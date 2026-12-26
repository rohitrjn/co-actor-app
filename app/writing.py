"""The writer: monologues, and scenes for two or three people. Drafts come from a brief, then from the actor's feedback."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Callable, Literal

from pydantic import BaseModel, Field

from . import claude, db

log = logging.getLogger("coactor")

WORDS_PER_MINUTE = 120  # spoken with room for pauses; conversation is nearer 150


class Paragraph(BaseModel):
    kind: Literal["speech", "action"]
    text: str


class Note(BaseModel):
    at: int = Field(description="Paragraph number, counting from 1")
    quote: str
    kind: Literal["turn", "unsaid", "body", "word"]
    comment: str


class Monologue(BaseModel):
    title: str
    character: str
    speaking_to: str
    just_before: str
    wants: str
    paragraphs: list[Paragraph]
    notes: list[Note]
    changes: str


class ScenePerson(BaseModel):
    name: str
    who: str
    wants: str


class SceneParagraph(Paragraph):
    speaker: str = Field(description="One of the characters' names, or empty for an action")


class Scene(BaseModel):
    title: str
    version: str
    heading: str
    situation: str
    characters: list[ScenePerson]
    paragraphs: list[SceneParagraph]
    notes: list[Note]
    changes: str


# A scene can start with up to three drafts, written side by side. Each gets its own way in, so they differ.
TAKES = [
    "Give me the clearest, strongest version of what I described.",
    "Someone else is writing the straightforward version. In yours, keep the real subject hidden: these people are busy with something ordinary, and it only comes out sideways.",
    "Others are writing the straightforward version and the one where the subject stays hidden. Surprise me: change who holds the power, or who needs whom, without leaving what I described.",
]


def in_words(rows: list[tuple[str, str]]) -> str:
    """The actor's choices in plain words. Empty ones are left for the writer to decide."""
    return "\n".join(f"{name}: {value}" for name, value in rows if value)


def common(brief: dict) -> list[tuple[str, str]]:
    words = round(brief["minutes"] * WORDS_PER_MINUTE)
    return [
        ("Mood", brief["mood"]),
        ("Language", claude.LANGUAGES[brief["language"]]),
        ("Length", f"about {brief['minutes']:g} minutes, which is about {words} spoken words"),
    ]


def describe_monologue(brief: dict) -> str:
    return in_words([
        ("What it's about", brief["about"]),
        ("The situation", brief["situation"]),
        ("The character", ", ".join(filter(None, [brief["gender"], brief["age"]]))),
        ("Speaking to", brief["speaking_to"]),
        *common(brief),
    ])


def describe_scene(brief: dict) -> str:
    people = [", ".join(filter(None, [p["who"], p["gender"]])) or "you decide who this is" for p in brief["people"]]
    return in_words([
        ("What it's about", brief["about"]),
        ("The situation", brief["situation"]),
        ("How many people", str(len(people))),
        *[(f"Person {number}", person) for number, person in enumerate(people, 1)],
        *common(brief),
    ])


@dataclass(frozen=True)
class Kind:
    prompt: str
    opening: str
    schema: type[BaseModel]
    describe: Callable[[dict], str]
    stages: dict[str, str]


KINDS = {
    "monologue": Kind("monologue.md", "Write me a monologue to practise with.", Monologue, describe_monologue, {
        "title": "Finding the person", "paragraphs": "Writing the monologue", "notes": "Adding notes for you",
    }),
    "scene": Kind("scene.md", "Write me a scene to practise with other actors.", Scene, describe_scene, {
        "title": "Finding the people", "paragraphs": "Writing the scene", "notes": "Adding notes for you",
    }),
}


def build_question(piece: dict, lineage: list[dict], request: str) -> list[dict]:
    """The brief and, for a new draft, the drafts and feedback that led here, oldest first."""
    reference, content = piece["reference"], []
    if reference.get("pdf"):
        content.append(claude.pdf_block(db.UPLOADS / f"{piece['id']}.pdf"))
    elif reference.get("text"):
        content.append({"type": "text", "text": f"<reference>\n{reference['text']}\n</reference>"})
    kind = KINDS[piece["kind"]]
    ask = [kind.opening, kind.describe(piece["brief"])]
    if content:
        ask.append("I've given you a reference. I want something in that spirit, but new.")
    if reference.get("research"):
        ask.append(f"<web_notes>\n{reference['research']}\n</web_notes>")
    if lineage:
        ask.append("You have already written this for me, and I've asked for changes. Here is how it went.")
        for number, draft in enumerate(lineage, 1):
            if draft["request"]:
                ask.append(f"I asked for:\n{draft['request']}")
            answer = kind.schema.model_validate(draft["result"]).model_dump_json()
            ask.append(f'<draft number="{number}">\n{answer}\n</draft>')
        ask.append(f"Now write the next draft, starting from draft {len(lineage)}. What I want changed:\n{request}")
    elif request:
        ask.append(request)
    content.append({"type": "text", "text": "\n\n".join(ask)})
    return content


def lineage_of(draft: dict) -> list[dict]:
    chain, parent_id = [], draft["parent_id"]
    while parent_id and (parent := db.get("drafts", parent_id)):
        chain.insert(0, parent)
        parent_id = parent["parent_id"]
    return chain


async def research(piece: dict) -> dict:
    """Look the world of the piece up once. The writing goes ahead without it if this fails."""
    try:
        notes, sources = await claude.look_up("research.md", KINDS[piece["kind"]].describe(piece["brief"]))
        found = {"research": notes, "sources": sources, "lookup_failed": False}
    except claude.ClaudeError as exc:
        log.warning("Online lookup skipped: %s", exc)
        found = {"research": "", "sources": [], "lookup_failed": True}
    reference = {**piece["reference"], **found}
    db.update("monologues", piece["id"], reference=reference)
    return {**piece, "reference": reference}


async def run(piece_id: str, draft_ids: list[str]):
    """Background job: fill in one or more drafts of a piece, side by side."""
    piece, drafts = db.get("monologues", piece_id), [db.get("drafts", draft_id) for draft_id in draft_ids]
    looked, failed = "research" in piece["reference"], piece["reference"].get("lookup_failed")
    first = not any(draft["parent_id"] for draft in drafts)
    try:
        if piece["brief"]["look_up"] and (not looked or (failed and first)):
            for draft in drafts:
                db.update("drafts", draft["id"], stage="Looking things up online")
            piece = await research(piece)
    except Exception as exc:
        for draft in drafts:
            db.fail("drafts", draft["id"], exc)
        return
    await asyncio.gather(*(write(piece, draft) for draft in drafts))


async def write(piece: dict, draft: dict):
    """Fill in one draft row, whatever happens."""
    kind, thinking = KINDS[piece["kind"]], "Thinking it through"
    try:
        db.update("drafts", draft["id"], stage=thinking)
        result, usage = await claude.ask(
            kind.prompt, build_question(piece, lineage_of(draft), draft["request"]), kind.schema, kind.stages, thinking,
            on_stage=lambda stage: db.update("drafts", draft["id"], stage=stage),
        )
        db.finish("drafts", draft["id"], result.model_dump(), usage)
        db.update("monologues", piece["id"], title=result.title)
    except Exception as exc:
        db.fail("drafts", draft["id"], exc)
