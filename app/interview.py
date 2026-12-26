"""Character interview: one question at a time, put to the character, answered by the actor.

Each question is written after reading everything the actor has said so far. The actor invents the answers; the app
never does. An answer is saved before anything else happens, so nothing the actor made up can be lost.
"""

import json
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field

from . import analysis, claude, db


class Area(NamedTuple):
    name: str
    covers: str


AREAS = {
    "self": Area("Who I am", "the body, the work of the hands, habits, what they are proud of, what others get wrong about them"),
    "past": Area("Where I come from", "the house, the street, the money, the rules, who taught them what"),
    "people": Area("The people in my life", "who they love, who they owe, who they lost, who they would call first"),
    "event": Area("Days I can't forget", "single days that changed them, seen from the inside, moment by moment"),
    "them": Area("Who I'm facing", "the history with the other person in the scene: the first meeting, the last good day, the unsaid thing"),
    "want": Area("What I want", "what they are after today, what they have wanted for years, what they fear will happen instead"),
    "hide": Area("What I hide", "what nobody in the scene knows, what they lie about, what they don't admit to themselves"),
    "place": Area("This place and its things", "the room or street of the scene, and the objects that mean something"),
    "before": Area("The hours before", "the day up to the first line: the last meal, the journey, the last conversation, the state they arrive in"),
}
AreaKey = Literal["self", "past", "people", "event", "them", "want", "hide", "place", "before"]

FIRST = "Taking in what you said"
STAGES = {"question": "Choosing the next question", "ways_in": "Finding ways in, if you need them"}
STORY_FIRST = "Reading your answers"
STORY_STAGES = {"story": "Putting your story in order", "carry": "Finding what to carry into the scene", "still_open": "Noting what's still open"}


class WaysIn(BaseModel):
    see: str = Field(description="Puts the actor in the place, through the senses")
    what_if: str = Field(description="One changed circumstance to try")
    do: str = Field(description="Something to do with the body, the hands or an object")


class Question(BaseModel):
    heard: str = Field(description="The detail you are following up, in one short sentence. Empty for the first question")
    aside: str = Field(description="A note to the actor, out of the interview. Usually empty")
    area: AreaKey
    quote: str = Field(description="Words from the script this question grows out of, copied exactly. Empty if none")
    question: str
    why: str
    ways_in: WaysIn


class Keepsake(BaseModel):
    words: str = Field(description="Copied exactly from one of the actor's answers")
    at: int
    moment: str = Field(description="Copied exactly from one line of the script")
    use: str


class Story(BaseModel):
    story: str
    carry: list[Keepsake]
    still_open: list[str]


def questions(interview_id: str) -> list[dict]:
    """Every question of an interview, oldest first."""
    return db.children("questions", "interview_id", interview_id)[::-1]


def transcript(rows: list[dict]) -> str:
    said = {"smaller": "(I couldn't see it yet. I asked for something smaller.)", "later": "(I left this one for later.)"}
    parts = []
    for n, row in enumerate(rows, 1):
        q = row["result"]
        parts.append(f"Question {n} [{q['area']}]: {q['question']}\nMy answer: {row['answer'] or said.get(row['outcome'], '')}")
    return "\n\n".join(parts)


def background(interview: dict) -> tuple[list[dict], dict]:
    """What every request starts with: the script, the role and the breakdown."""
    breakdown = db.get("breakdowns", interview["breakdown_id"])
    script = db.get("scripts", breakdown["script_id"])
    result = breakdown["result"]
    known = {k: result[k] for k in ("one_liner", "circumstances", "characters", "beats")}
    ask = [
        f"The script's title is: {script['title']}",
        f"I am playing: {result['role']}",
        f"The interview is in {claude.LANGUAGES[interview['language']]}.",
    ]
    if breakdown["notes"]:
        ask.append(f"What you should know from me:\n{breakdown['notes']}")
    ask.append(f"A teacher's breakdown of the scene:\n<breakdown>\n{json.dumps(known, ensure_ascii=False)}\n</breakdown>")
    return [analysis.source(script), {"type": "text", "text": "\n\n".join(ask)}], script


def build_question(interview: dict, about: str) -> list[dict]:
    content, _ = background(interview)
    rows = [row for row in questions(interview["id"]) if row["outcome"]]
    ask = ["The areas:\n" + "\n".join(
        f"- {key}: {area.name}. {area.covers}. Answered so far: {sum(r['outcome'] == 'answered' and r['result']['area'] == key for r in rows)}"
        for key, area in AREAS.items())]
    if rows:
        ask.append(f"<interview>\n{transcript(rows)}\n</interview>")
    if about:
        ask.append(f"I'd like you to ask me about this area next: {about}.")
    elif not rows:
        ask.append("I'm ready. Ask me the first question.")
    elif rows[-1]["outcome"] == "smaller":
        ask.append("I can't see the last one yet. Ask me something much smaller about the same thing.")
    elif rows[-1]["outcome"] == "later":
        ask.append("I left the last one for later. Ask me about something else.")
    else:
        ask.append("Ask me the next question.")
    return [*content, {"type": "text", "text": "\n\n".join(ask)}]


def said_in(quote: str, text: str) -> bool:
    squash = lambda s: " ".join(s.split()).casefold()
    return bool(quote.strip()) and squash(quote) in squash(text)


def script_text(script: dict) -> str | None:
    """The script's words, to check quotes against. A PDF's text is too unreliable for that."""
    return None if script["kind"] == "pdf" else "\n".join(b["text"] for b in script["blocks"])


async def ask_next(question_id: str, about: str = ""):
    """Background job: fill in the next question, whatever happens.

    The question is saved as soon as it is written, so the actor can start imagining while the ways in still arrive.
    """
    def keep_real_quote(part: dict) -> dict:
        return part if words is None or said_in(part["quote"], words) else part | {"quote": ""}

    try:
        interview = db.get("interviews", db.get("questions", question_id)["interview_id"])
        content = build_question(interview, about)
        words = script_text(background(interview)[1])
        result, usage = await claude.ask(
            "interview.md", content, Question, STAGES, FIRST, effort="low",
            on_stage=lambda stage: db.update("questions", question_id, stage=stage),
            early=("ways_in", lambda part: db.update("questions", question_id, result=keep_real_quote(part))),
        )
        db.finish("questions", question_id, keep_real_quote(result.model_dump()), usage)
    except Exception as exc:
        db.fail("questions", question_id, exc)


async def gather(interview_id: str):
    """Background job: put the actor's own answers together as one story."""
    try:
        interview = db.get("interviews", interview_id)
        rows = [row for row in questions(interview_id) if row["outcome"]]
        content, script = background(interview)
        content.append({"type": "text", "text": f"<interview>\n{transcript(rows)}\n</interview>\n\nThe interview is over for now. Give me my story."})
        result, usage = await claude.ask(
            "interview_story.md", content, Story, STORY_STAGES, STORY_FIRST,
            on_stage=lambda stage: db.update("interviews", interview_id, stage=stage),
        )
        answers, words = "\n".join(row["answer"] for row in rows), script_text(script)
        # Only what the actor really said, beside a line that is really there.
        result.carry = [k for k in result.carry if said_in(k.words, answers) and (words is None or said_in(k.moment, words))]
        db.finish("interviews", interview_id, result.model_dump() | {"answers": sum(r["outcome"] == "answered" for r in rows)}, usage)
    except Exception as exc:
        db.fail("interviews", interview_id, exc)
