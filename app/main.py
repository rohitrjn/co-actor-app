"""Co-actor: the web app. Run with ./start.command or `uvicorn app.main:app`."""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import segno
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import access, actions, analysis, claude, db, extract, interview, partner, views, writing

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
jobs: set[asyncio.Task] = set()


def add_samples():
    """Put each example in once, so there is something to look at on day one."""
    if not db.meta("sample_added"):
        parsed = extract.from_text((SAMPLES / "kiraya.txt").read_text(encoding="utf-8"))
        script_id = db.insert("scripts", title="Kiraya", filename="kiraya.txt", is_sample=1, **parsed)
        result = json.loads((SAMPLES / "kiraya_breakdown.json").read_text(encoding="utf-8"))
        db.insert(
            "breakdowns", script_id=script_id, role="VIKRAM", language="english", notes="",
            status="done", result=analysis.Breakdown.model_validate(result).model_dump(),
        )
        db.set_meta("sample_added", "1")
    for kind, shape in (("monologue", Brief), ("scene", SceneBrief)):
        if not db.meta(f"sample_{kind}_added"):
            sample = json.loads((SAMPLES / f"{kind}.json").read_text(encoding="utf-8"))
            result = writing.KINDS[kind].schema.model_validate(sample["result"]).model_dump()
            piece_id = db.insert(
                "monologues", kind=kind, title=result["title"], reference={},
                brief=shape(**sample["brief"]).model_dump() | {"is_sample": True},
            )
            db.insert("drafts", monologue_id=piece_id, request="", status="done", result=result)
            db.set_meta(f"sample_{kind}_added", "1")


def start(work):
    """Run a job in the background and keep hold of it until it ends."""
    job = asyncio.create_task(work)
    jobs.add(job)
    job.add_done_callback(jobs.discard)


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    add_samples()
    yield
    for job in jobs:
        job.cancel()


app = FastAPI(title="Co-actor", lifespan=lifespan)
# There are no logins, so answer only to this computer's own address. This stops another
# website from pointing its name here and reading your scripts.
app.middleware("http")(access.guard)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=access.allowed_hosts())


def find(table: str, row_id: str) -> dict:
    row = db.get(table, row_id)
    if not row:
        raise HTTPException(404, "This isn't here any more. It may have been deleted.")
    return row


async def need_claude():
    if not await asyncio.to_thread(claude.connected):
        raise HTTPException(409, claude.NOT_CONNECTED)


@app.get("/api/status")
def status():
    return {"connected": claude.connected()}


@app.get("/api/scripts")
def list_scripts():
    return db.scripts()


@app.post("/api/scripts/upload", status_code=201)
def upload_script(file: UploadFile = File(...)):
    filename = Path(file.filename or "script").name
    data = file.file.read(extract.MAX_BYTES + 1)
    try:
        parsed = extract.extract(filename, data)
    except extract.ScriptError as exc:
        raise HTTPException(400, str(exc)) from exc
    title = Path(filename).stem.replace("_", " ").strip() or "Untitled"
    script_id = db.insert("scripts", title=title, filename=filename, **parsed)
    (db.UPLOADS / f"{script_id}{Path(filename).suffix.lower()}").write_bytes(data)
    return {"id": script_id}


class PastedScript(BaseModel):
    title: str = Field(default="", max_length=200)
    text: str = Field(max_length=2_000_000)


@app.post("/api/scripts/paste", status_code=201)
def paste_script(body: PastedScript):
    try:
        parsed = extract.from_text(body.text)
    except extract.ScriptError as exc:
        raise HTTPException(400, str(exc)) from exc
    title = body.title.strip() or "Untitled scene"
    return {"id": db.insert("scripts", title=title, filename="", **parsed)}


@app.get("/api/scripts/{script_id}")
def get_script(script_id: str):
    return {**find("scripts", script_id), "breakdowns": db.children("breakdowns", "script_id", script_id)}


@app.get("/api/scripts/{script_id}/file")
def get_script_file(script_id: str):
    script = find("scripts", script_id)
    path = db.UPLOADS / f"{script_id}.pdf"
    if script["kind"] != "pdf" or not path.exists():
        raise HTTPException(404, "There is no PDF for this script.")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")


@app.delete("/api/scripts/{script_id}", status_code=204)
def delete_script(script_id: str):
    find("scripts", script_id)
    db.delete("scripts", script_id)


class BreakdownRequest(BaseModel):
    role: str = Field(default="", max_length=100)
    language: str = Field(default="english", pattern="^(english|hinglish|hindi)$")
    notes: str = Field(default="", max_length=4000)


@app.post("/api/scripts/{script_id}/breakdowns", status_code=202)
async def start_breakdown(script_id: str, body: BreakdownRequest):
    find("scripts", script_id)
    await need_claude()
    if any(b["status"] == "running" for b in db.children("breakdowns", "script_id", script_id)):
        raise HTTPException(409, "A breakdown of this script is already being written.")
    breakdown_id = db.insert(
        "breakdowns", script_id=script_id, role=body.role.strip(), language=body.language,
        notes=body.notes.strip(), status="running", stage="Reading the script",
    )
    start(analysis.run(breakdown_id))
    return {"id": breakdown_id}


@app.get("/api/breakdowns/{breakdown_id}")
def get_breakdown(breakdown_id: str):
    return find("breakdowns", breakdown_id)


class Checked(BaseModel):
    checked: list[str] = Field(max_length=200)


@app.put("/api/breakdowns/{breakdown_id}/checked", status_code=204)
def save_checked(breakdown_id: str, body: Checked):
    find("breakdowns", breakdown_id)
    db.update("breakdowns", breakdown_id, checked=body.checked)


@app.get("/api/teachers")
def list_teachers():
    return [{"key": key, **teacher._asdict()} for key, teacher in views.TEACHERS.items()]


@app.get("/api/breakdowns/{breakdown_id}/views")
def list_views(breakdown_id: str):
    find("breakdowns", breakdown_id)
    return db.children("views", "breakdown_id", breakdown_id)


class ViewRequest(BaseModel):
    lens: Literal["readings", "stanislavski", "chekhov", "adler", "meisner", "hagen"]


@app.post("/api/breakdowns/{breakdown_id}/views", status_code=202)
async def start_view(breakdown_id: str, body: ViewRequest):
    """Write one view, or hand back the one that is already written or on its way."""
    if find("breakdowns", breakdown_id)["status"] != "done":
        raise HTTPException(409, "Finish the breakdown first.")
    await need_claude()
    for old in db.children("views", "breakdown_id", breakdown_id):
        if old["lens"] == body.lens:
            if old["status"] != "failed":
                return {"id": old["id"]}
            db.delete("views", old["id"])
    view_id = db.insert("views", breakdown_id=breakdown_id, lens=body.lens, status="running", stage="Reading the script again")
    start(views.run(view_id))
    return {"id": view_id}


@app.get("/api/views/{view_id}")
def get_view(view_id: str):
    return find("views", view_id)


@app.get("/api/scripts/{script_id}/partner")
def get_script_partner(script_id: str):
    find("scripts", script_id)
    return next(iter(db.children("partners", "script_id", script_id)), None)


@app.post("/api/scripts/{script_id}/partner", status_code=202)
async def start_partner(script_id: str):
    """Teach the scene partner this script's lines, once."""
    script = find("scripts", script_id)
    if partner.too_long(script):
        raise HTTPException(409, partner.TOO_LONG)
    await need_claude()
    for old in db.children("partners", "script_id", script_id):
        if old["status"] != "failed":
            return {"id": old["id"]}
        db.delete("partners", old["id"])
    partner_id = db.insert("partners", script_id=script_id, status="running", stage=partner.FIRST)
    start(partner.run(partner_id))
    return {"id": partner_id}


@app.get("/api/partners/{partner_id}")
def get_partner(partner_id: str):
    return find("partners", partner_id)


# ---------- Character interview ----------


def whole_interview(row: dict) -> dict:
    breakdown = find("breakdowns", row["breakdown_id"])
    return {**row, "role": breakdown["result"]["role"], "questions": interview.questions(row["id"])}


def next_question(interview_id: str, about: str = "") -> str:
    question_id = db.insert("questions", interview_id=interview_id, status="running", stage=interview.FIRST)
    start(interview.ask_next(question_id, about))
    return question_id


@app.get("/api/breakdowns/{breakdown_id}/interview")
def get_breakdown_interview(breakdown_id: str):
    breakdown = find("breakdowns", breakdown_id)
    if breakdown["status"] != "done":
        raise HTTPException(409, "Finish the breakdown first.")
    script = find("scripts", breakdown["script_id"])
    row = next(iter(db.children("interviews", "breakdown_id", breakdown_id)), None)
    return {
        "script": {"id": script["id"], "title": script["title"]}, "role": breakdown["result"]["role"], "language": breakdown["language"],
        "areas": {key: area.name for key, area in interview.AREAS.items()}, "interview": row and whole_interview(row),
    }


class InterviewRequest(BaseModel):
    language: Literal["english", "hinglish", "hindi"]


@app.post("/api/breakdowns/{breakdown_id}/interview", status_code=202)
async def start_interview(breakdown_id: str, body: InterviewRequest):
    """Begin the interview, or hand back the one that has begun."""
    if find("breakdowns", breakdown_id)["status"] != "done":
        raise HTTPException(409, "Finish the breakdown first.")
    await need_claude()
    for old in db.children("interviews", "breakdown_id", breakdown_id):
        return whole_interview(old)
    interview_id = db.insert("interviews", breakdown_id=breakdown_id, language=body.language)
    next_question(interview_id)
    return whole_interview(find("interviews", interview_id))


@app.get("/api/interviews/{interview_id}")
def get_interview(interview_id: str):
    return whole_interview(find("interviews", interview_id))


@app.delete("/api/interviews/{interview_id}", status_code=204)
def delete_interview(interview_id: str):
    find("interviews", interview_id)
    db.delete("interviews", interview_id)


@app.get("/api/questions/{question_id}")
def get_question(question_id: str):
    return find("questions", question_id)


class Answer(BaseModel):
    answer: str = Field(default="", max_length=20_000)
    outcome: Literal["answered", "smaller", "later"] = "answered"


@app.post("/api/questions/{question_id}/answer", status_code=202)
async def answer_question(question_id: str, body: Answer):
    """Save the answer first, then ask the next question. If Claude can't be reached, the answer is still safe."""
    row = find("questions", question_id)
    answer = body.answer.strip()
    if row["status"] != "done" or row["outcome"]:
        raise HTTPException(409, "This question has already been answered. Reload the page to see where you are.")
    if body.outcome == "answered" and not answer:
        raise HTTPException(400, "Write your answer first.")
    db.update("questions", question_id, answer=answer if body.outcome == "answered" else "", outcome=body.outcome)
    return {"id": next_question(row["interview_id"])}


class Rewritten(BaseModel):
    answer: str = Field(min_length=1, max_length=20_000)


@app.put("/api/questions/{question_id}/answer", status_code=204)
def change_answer(question_id: str, body: Rewritten):
    if not find("questions", question_id)["outcome"]:
        raise HTTPException(409, "This question hasn't been answered yet.")
    if not body.answer.strip():
        raise HTTPException(400, "Write your answer first.")
    db.update("questions", question_id, answer=body.answer.strip(), outcome="answered")


class NextQuestion(BaseModel):
    about: interview.AreaKey | None = None


@app.post("/api/interviews/{interview_id}/questions", status_code=202)
async def ask_another(interview_id: str, body: NextQuestion):
    """Ask again after a problem, or change the subject. A question nobody answered is replaced."""
    find("interviews", interview_id)
    await need_claude()
    waiting = [q for q in interview.questions(interview_id) if not q["outcome"]]
    if any(q["status"] == "running" for q in waiting):
        raise HTTPException(409, "The next question is already on its way.")
    for old in waiting:
        db.delete("questions", old["id"])
    return {"id": next_question(interview_id, body.about or "")}


@app.post("/api/interviews/{interview_id}/story", status_code=202)
async def gather_story(interview_id: str):
    row = find("interviews", interview_id)
    if not any(q["outcome"] == "answered" for q in interview.questions(interview_id)):
        raise HTTPException(409, "Answer a few questions first. Your story is made from your answers.")
    await need_claude()
    if row["status"] != "running":
        db.update("interviews", interview_id, status="running", stage=interview.STORY_FIRST, error="")
        start(interview.gather(interview_id))
    return {"id": interview_id}


# ---------- Actioning ----------


@app.get("/api/breakdowns/{breakdown_id}/actions")
def get_actions(breakdown_id: str):
    breakdown = find("breakdowns", breakdown_id)
    if breakdown["status"] != "done":
        raise HTTPException(409, "Finish the breakdown first.")
    script = find("scripts", breakdown["script_id"])
    lines = actions.cues(script)
    names = actions.speakers(lines or [])
    return {
        "script": {"id": script["id"], "title": script["title"]}, "language": breakdown["language"], "role": breakdown["result"]["role"],
        "cues": lines, "speakers": names, "speaker": actions.part_of(breakdown["result"]["role"], names),
        # A PDF gives page numbers, not lines, so its beats can't be placed.
        "beats": [{"at": b["at"], "title": b["title"]} for b in breakdown["result"]["beats"]] if script["kind"] != "pdf" else [],
        "actions": next(iter(db.children("actions", "breakdown_id", breakdown_id)), None),
    }


class ActionsRequest(BaseModel):
    speaker: str = Field(max_length=200)
    want: str = Field(default="", max_length=1000)


@app.post("/api/breakdowns/{breakdown_id}/actions", status_code=201)
def start_actions(breakdown_id: str, body: ActionsRequest):
    """Divide the actor's lines into thoughts, once. This needs no Claude."""
    sheet = get_actions(breakdown_id)
    if sheet["actions"]:
        return sheet["actions"]
    if body.speaker not in sheet["speakers"]:
        raise HTTPException(400, "Choose which part is yours.")
    actions_id = db.insert(
        "actions", breakdown_id=breakdown_id, speaker=body.speaker, want=body.want.strip(),
        thoughts=actions.thoughts(sheet["cues"], body.speaker),
    )
    return find("actions", actions_id)


class Thought(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    line: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=20_000)
    to: str = Field(default="", max_length=200)
    verb: str = Field(default="", max_length=80)


class ActionsChange(BaseModel):
    want: str = Field(default="", max_length=1000)
    thoughts: list[Thought] = Field(min_length=1, max_length=3000)


@app.put("/api/actions/{actions_id}", status_code=204)
def save_actions(actions_id: str, body: ActionsChange):
    find("actions", actions_id)
    db.update("actions", actions_id, want=body.want.strip(), thoughts=[t.model_dump() | {"verb": t.verb.strip()} for t in body.thoughts])


@app.get("/api/actions/{actions_id}")
def get_action_sheet(actions_id: str):
    return find("actions", actions_id)


@app.delete("/api/actions/{actions_id}", status_code=204)
def delete_actions(actions_id: str):
    find("actions", actions_id)
    db.delete("actions", actions_id)


@app.post("/api/actions/{actions_id}/review", status_code=202)
async def review_actions(actions_id: str):
    row = find("actions", actions_id)
    if row["status"] == "running":
        return {"id": actions_id}
    if not actions.fresh(row):
        raise HTTPException(409, "Choose a verb first, or change one. The coach has already seen the rest.")
    await need_claude()
    db.update("actions", actions_id, status="running", stage=actions.FIRST, error="")
    start(actions.run(actions_id))
    return {"id": actions_id}


# ---------- Monologues and scenes ----------


class AnyBrief(BaseModel):
    about: str = Field(min_length=1, max_length=1000)
    situation: str = Field(default="", max_length=2000)
    mood: str = Field(default="", max_length=200)
    language: Literal["english", "hinglish", "hindi"] = "hinglish"
    minutes: float = Field(default=2, ge=0.5, le=10)
    look_up: bool = True


class Brief(AnyBrief):
    gender: str = Field(default="", max_length=60)
    age: str = Field(default="", max_length=60)
    speaking_to: str = Field(default="", max_length=200)


class Person(BaseModel):
    who: str = Field(default="", max_length=200)
    gender: str = Field(default="", max_length=60)


class SceneBrief(AnyBrief):
    people: list[Person] = Field(min_length=2, max_length=3)
    takes: int = Field(default=3, ge=1, le=len(writing.TAKES))


async def begin(kind: str, shape: type[AnyBrief], brief: str, reference_text: str, file: UploadFile | None, requests):
    """Store a new piece with its reference, and start its first drafts."""
    try:
        wanted = shape.model_validate_json(brief)
    except ValidationError as exc:
        raise HTTPException(400, f"Say what the {kind} is about, then try again.") from exc
    await need_claude()
    reference, data = {}, None
    if file and file.filename:
        data = await file.read(extract.MAX_BYTES + 1)
        try:
            parsed = extract.extract(Path(file.filename).name, data)
        except extract.ScriptError as exc:
            raise HTTPException(400, str(exc)) from exc
        reference = {"name": Path(file.filename).name}
        if parsed["kind"] == "pdf":
            reference["pdf"] = True
        else:
            reference["text"] = "\n".join(b["text"] for b in parsed["blocks"])
    elif reference_text.strip():
        reference = {"name": "Pasted text", "text": reference_text.strip()}
    piece_id = db.insert("monologues", kind=kind, title=f"New {kind}", brief=wanted.model_dump(), reference=reference)
    if reference.get("pdf"):
        (db.UPLOADS / f"{piece_id}.pdf").write_bytes(data)
    draft_ids = [db.insert("drafts", monologue_id=piece_id, request=request, status="running") for request in requests(wanted)]
    start(writing.run(piece_id, draft_ids))
    return {"id": piece_id}


@app.get("/api/monologues")
def list_monologues():
    return db.pieces("monologue")


@app.post("/api/monologues", status_code=202)
async def start_monologue(brief: str = Form(), reference_text: str = Form("", max_length=60_000), file: UploadFile | None = None):
    return await begin("monologue", Brief, brief, reference_text, file, lambda wanted: [""])


@app.get("/api/scenes")
def list_scenes():
    return db.pieces("scene")


@app.post("/api/scenes", status_code=202)
async def start_scene(brief: str = Form(), reference_text: str = Form("", max_length=60_000), file: UploadFile | None = None):
    return await begin("scene", SceneBrief, brief, reference_text, file, lambda wanted: writing.TAKES[: wanted.takes])


@app.get("/api/pieces/{piece_id}")
def get_piece(piece_id: str):
    return {**find("monologues", piece_id), "drafts": db.children("drafts", "monologue_id", piece_id)}


@app.delete("/api/pieces/{piece_id}", status_code=204)
def delete_piece(piece_id: str):
    find("monologues", piece_id)
    db.delete("monologues", piece_id)


class DraftRequest(BaseModel):
    parent_id: str | None = None  # None writes a first draft again
    request: str = Field(default="", max_length=8000)
    situation: str = Field(default="", max_length=2000)  # the new situation, if the actor changed it


@app.post("/api/pieces/{piece_id}/drafts", status_code=202)
async def start_draft(piece_id: str, body: DraftRequest):
    find("monologues", piece_id)
    drafts = db.children("drafts", "monologue_id", piece_id)
    request = body.request.strip()
    if situation := body.situation.strip():
        request = f"The situation has changed. It is now:\n{situation}\n\n{request}".strip()
    if body.parent_id:
        if not any(d["id"] == body.parent_id and d["status"] == "done" for d in drafts):
            raise HTTPException(404, "That draft isn't here any more.")
        if not request:
            raise HTTPException(400, "Say what you'd like to change.")
    await need_claude()
    if any(d["status"] == "running" and (d["parent_id"] or not body.parent_id) for d in drafts):
        raise HTTPException(409, "A new draft is already being written.")
    draft_id = db.insert("drafts", monologue_id=piece_id, parent_id=body.parent_id, request=request, status="running")
    start(writing.run(piece_id, [draft_id]))
    return {"id": draft_id}


@app.get("/api/drafts/{draft_id}")
def get_draft(draft_id: str):
    return find("drafts", draft_id)


@app.post("/api/drafts/{draft_id}/script", status_code=201)
def draft_to_script(draft_id: str):
    """Copy a finished draft into Scripts, where it can be broken down like any other scene."""
    result = find("drafts", draft_id)["result"]
    copied = db.meta(f"script_of_{draft_id}")
    if copied and db.get("scripts", copied):
        return {"id": copied}
    if not result:
        raise HTTPException(409, "This draft isn't finished yet.")
    if "characters" in result:
        names = [person["name"].strip().upper() for person in result["characters"]]
        blocks = [{"type": "scene", "text": result["heading"]}]
        for p in result["paragraphs"]:
            if p["kind"] == "speech":
                blocks += [{"type": "character", "text": p["speaker"].strip().upper()}, {"type": "dialogue", "text": p["text"]}]
            else:
                blocks.append({"type": "action", "text": p["text"]})
    else:
        names = [result["character"].split(",")[0].split("(")[0].strip().upper() or "SPEAKER"]
        blocks = [{"type": "action", "text": result["just_before"]}, {"type": "character", "text": names[0]}]
        blocks += [{"type": "dialogue" if p["kind"] == "speech" else "action", "text": p["text"]} for p in result["paragraphs"]]
    script_id = db.insert("scripts", title=result["title"], filename="", kind="text", blocks=blocks, characters=names, pages=0)
    db.set_meta(f"script_of_{draft_id}", script_id)
    return {"id": script_id}


# ---------- Phone ----------


@app.get("/api/phone")
def phone(request: Request):
    """The link for a phone, with its QR code. Only this Mac may ask, because the link carries the key."""
    if not access.is_this_mac(request):
        raise HTTPException(403, "Open this on your Mac.")
    address = access.wifi_address() if access.PHONE else None
    if not address:
        return {"on": access.PHONE, "link": None}
    link = f"http://{address}:{request.url.port}/?key={access.key()}"
    return {"on": True, "link": link, "qr": segno.make(link, error="m").svg_data_uri(scale=6, border=3, light="#fff")}


class FreshFiles(StaticFiles):
    """Have browsers check for a newer version every time, so an update never mixes with old files."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", FreshFiles(directory=ROOT / "static", html=True), name="static")
