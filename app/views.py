"""Ways to see a scene: different readings of it, and what well-known acting teachers would do with it.

Each view is its own Claude call, made only when the actor asks for it and then kept with the breakdown.
To add a teacher, add a line to TEACHERS and a file with the same name in prompts/teachers/.
"""

import json
from typing import NamedTuple

from pydantic import BaseModel, Field

from . import analysis, claude, db


class Teacher(NamedTuple):
    name: str
    short: str
    about: str


TEACHERS = {
    "stanislavski": Teacher("Konstantin Stanislavski", "Stanislavski", "What would you do if you were in these circumstances? Find what the character needs, moment by moment, and do it with real physical actions."),
    "chekhov": Teacher("Michael Chekhov", "Chekhov", "Start from imagination and the body. Find one big gesture that holds the character's whole want, and sense the atmosphere of the room."),
    "adler": Teacher("Stella Adler", "Adler", "Imagination over private memory. Build the world, the class and the past in detail, and find what is large in the scene."),
    "meisner": Teacher("Sanford Meisner", "Meisner", "Put your attention on the other person. Really do things, and let what they do change you."),
    "hagen": Teacher("Uta Hagen", "Hagen", "Find yourself in the role through exact, ordinary behaviour: real objects, the moment before, and simple questions answered honestly."),
}


class Proof(BaseModel):
    at: int = Field(description="Block number, or page number for a PDF")
    quote: str = Field(description="Exact words from that one line")
    how_it_reads: str


class Reading(BaseModel):
    name: str
    idea: str
    proof: list[Proof]
    play_it: str
    costs: str


class Readings(BaseModel):
    readings: list[Reading]
    try_it: str


class Idea(BaseModel):
    name: str
    means: str
    here: str


class Moment(BaseModel):
    at: int = Field(description="Block number, or page number for a PDF")
    quote: str = Field(description="Exact words from that one line")
    work: str


class Exercise(BaseModel):
    what: str
    how: str


class TeacherView(BaseModel):
    first_look: str
    ideas: list[Idea]
    moment: Moment
    exercises: list[Exercise]
    argues: str
    careful: str


READING_STAGES = {"readings": "Finding other ways in", "try_it": "Choosing an exercise"}
TEACHER_STAGES = {
    "first_look": "Looking with their eyes", "ideas": "Applying their ideas", "moment": "Choosing the key moment",
    "exercises": "Choosing exercises", "argues": "Finding where they'd disagree",
}


def build_question(script: dict, breakdown: dict, lens: str) -> list[dict]:
    result = breakdown["result"]
    known = {k: result[k] for k in ("one_liner", "circumstances", "characters", "beats")}
    ask = [
        f"The script's title is: {script['title']}",
        f"I am playing: {result['role']}",
        f"Write your notes in {claude.LANGUAGES[breakdown['language']]}.",
    ]
    if breakdown["notes"]:
        ask.append(f"What you should know from me:\n{breakdown['notes']}")
    ask.append(f"The breakdown I already have:\n<breakdown>\n{json.dumps(known, ensure_ascii=False)}\n</breakdown>")
    if lens in TEACHERS:
        approach = (claude.PROMPTS / "teachers" / f"{lens}.md").read_text(encoding="utf-8")
        ask.append(f"<teacher>\n{approach}</teacher>\n\nShow me this scene the way {TEACHERS[lens].name} would work on it.")
    else:
        ask.append("Show me two or three different ways to look at this scene.")
    return [analysis.source(script), {"type": "text", "text": "\n\n".join(ask)}]


async def run(view_id: str):
    """Background job: fill in one view, whatever happens."""
    row = db.get("views", view_id)
    breakdown = db.get("breakdowns", row["breakdown_id"])
    teacher = row["lens"] in TEACHERS
    try:
        result, usage = await claude.ask(
            "teacher_view.md" if teacher else "readings.md",
            build_question(db.get("scripts", breakdown["script_id"]), breakdown, row["lens"]),
            TeacherView if teacher else Readings, TEACHER_STAGES if teacher else READING_STAGES, "Reading the script again",
            on_stage=lambda stage: db.update("views", view_id, stage=stage),
        )
        db.finish("views", view_id, result.model_dump(), usage)
    except Exception as exc:
        db.fail("views", view_id, exc)
