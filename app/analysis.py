"""Script breakdown: one Claude call that returns a structured set of notes."""

from pydantic import BaseModel, Field

from . import claude, db, extract


class Circumstances(BaseModel):
    where_and_when: str
    moment_before: str
    stakes: str
    world: str


class Character(BaseModel):
    name: str
    who: str
    wants: str
    hiding: str
    wants_underneath: str
    obstacle: str
    contradiction: str


class Beat(BaseModel):
    title: str
    at: int = Field(description="Block number, or page number for a PDF, where the beat starts")
    opening_words: str
    what_happens: str
    playing: str
    unsaid: str
    power: str
    body: str


class Detail(BaseModel):
    at: int = Field(description="Block number, or page number for a PDF")
    quote: str
    why_it_matters: str
    use_it: str


class Advice(BaseModel):
    what: str
    why: str


class Exercise(BaseModel):
    focus: str
    how: str


class Breakdown(BaseModel):
    role: str
    one_liner: str
    story: str
    circumstances: Circumstances
    characters: list[Character]
    dynamic: str
    beats: list[Beat]
    arc: list[str]
    easy_to_miss: list[Detail]
    do: list[Advice]
    dont: list[Advice]
    dont_forget: list[str]
    work_on: list[Exercise]
    questions: list[str]
    inner_voice: str


# Shown while the breakdown is being written, as each part starts to arrive.
STAGES = {
    "one_liner": "Finding the conflict",
    "circumstances": "Setting the circumstances",
    "characters": "Working out what each character wants",
    "beats": "Marking the beats",
    "easy_to_miss": "Looking for what's easy to miss",
    "do": "Writing dos and don'ts",
    "work_on": "Choosing exercises",
    "inner_voice": "Finding the inner voice",
}


def source(script: dict) -> dict:
    """The script itself, the way Claude reads it."""
    if script["kind"] == "pdf":
        return claude.pdf_block(db.UPLOADS / f"{script['id']}.pdf")
    return {"type": "text", "text": f"<script>\n{extract.numbered(script['blocks'])}\n</script>"}


def build_question(script: dict, role: str, language: str, notes: str) -> list[dict]:
    ask = [
        f"Break down this script. Its title is: {script['title']}",
        f"I am playing: {role}" if role else "I haven't been given a role yet.",
        f"Write your notes in {claude.LANGUAGES[language]}.",
    ]
    if notes:
        ask.append(f"What you should know from me:\n{notes}")
    return [source(script), {"type": "text", "text": "\n\n".join(ask)}]


async def run(breakdown_id: str):
    """Background job: fill in a breakdown row, whatever happens."""
    row = db.get("breakdowns", breakdown_id)
    script = db.get("scripts", row["script_id"])
    try:
        result, usage = await claude.ask(
            "script_breakdown.md", build_question(script, row["role"], row["language"], row["notes"]),
            Breakdown, STAGES, "Reading the script",
            on_stage=lambda stage: db.update("breakdowns", breakdown_id, stage=stage),
        )
        db.finish("breakdowns", breakdown_id, result.model_dump(), usage)
    except Exception as exc:
        db.fail("breakdowns", breakdown_id, exc)
