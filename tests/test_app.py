import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app import access
from app import claude as engine
from app import db
from app.main import ViewRequest, app


@pytest.fixture(scope="module")
def client():
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5000)) as c:
        yield c


class Fake:
    """The stand-in for Claude Code: set what goes wrong, read what it was sent."""

    def __init__(self, folder: Path):
        self.folder = folder

    def go_wrong(self, mode: str):
        (self.folder / "mode").write_text(mode)
        engine.forget_connection()

    @property
    def requests(self) -> list[dict]:
        return [json.loads(line) for line in (self.folder / "requests").read_text().splitlines()]


@pytest.fixture
def claude(monkeypatch, tmp_path):
    monkeypatch.setenv("COACTOR_CLAUDE", str(Path(__file__).parent / "fake_claude.py"))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    engine.forget_connection()
    yield Fake(tmp_path)
    engine.forget_connection()


def paste(client, text="MEERA\nSuno.\n\nKABIR\nBolo."):
    return client.post("/api/scripts/paste", json={"title": "Test", "text": text}).json()["id"]


def run(client, script_id, **body):
    res = client.post(f"/api/scripts/{script_id}/breakdowns", json=body)
    assert res.status_code == 202, res.text
    for _ in range(200):
        row = client.get(f"/api/breakdowns/{res.json()['id']}").json()
        if row["status"] != "running":
            return row
        time.sleep(0.02)
    raise AssertionError("breakdown never finished")


def test_sample_is_there_and_every_reference_is_right(client):
    sample = next(s for s in client.get("/api/scripts").json() if s["is_sample"])
    full = client.get(f"/api/scripts/{sample['id']}").json()
    result, blocks = full["breakdowns"][0]["result"], full["blocks"]
    for detail in result["easy_to_miss"]:
        assert detail["quote"] in blocks[detail["at"] - 1]["text"]
    ats = [b["at"] for b in result["beats"]]
    assert ats == sorted(ats)
    for beat in result["beats"]:
        nearby = " ".join(b["text"] for b in blocks[beat["at"] - 1 : beat["at"] + 2])
        assert beat["opening_words"] in nearby


def test_without_claude_the_app_says_so(client):
    assert client.get("/api/status").json() == {"connected": False}
    res = client.post(f"/api/scripts/{paste(client)}/breakdowns", json={})
    assert res.status_code == 409 and "isn't connected" in res.json()["detail"]


def test_breakdown_of_a_text_script(client, claude):
    row = run(client, paste(client), role="MEERA", language="hinglish", notes="Self tape on Friday")
    assert row["status"] == "done", row["error"]
    assert row["result"]["beats"] and row["output_tokens"] == 3400
    sent = claude.requests[0]
    args = dict(zip(sent["args"], sent["args"][1:]))
    assert args["--model"] == engine.MODEL and args["--effort"] == engine.EFFORT
    assert args["--tools"] == "" and args["--setting-sources"] == "" and "--strict-mcp-config" in args
    assert sent["cwd"] == []  # it starts in an empty folder
    script, ask = (part["text"] for part in sent["content"])
    assert "[2] (dialogue) Suno." in script
    assert "MEERA" in ask and "Hinglish" in ask and "Self tape on Friday" in ask


def test_breakdown_of_a_pdf_sends_the_pdf_itself(client, claude):
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(612, 792)
    writer.write(out)
    up = client.post("/api/scripts/upload", files={"file": ("My_scene.pdf", out.getvalue())})
    script_id = up.json()["id"]
    assert client.get(f"/api/scripts/{script_id}").json()["title"] == "My scene"
    assert client.get(f"/api/scripts/{script_id}/file").content == out.getvalue()
    assert run(client, script_id)["status"] == "done"
    assert claude.requests[0]["content"][0]["source"]["media_type"] == "application/pdf"


@pytest.mark.parametrize(
    "mode,words",
    [
        ("refusal", "declined"), ("schema", "incomplete"), ("login", "isn't connected"), ("credit", "isn't connected"),
        ("429", "too many requests"), ("500", "on its side"), ("limit", "resets 9pm"), ("offline", "internet"),
        ("crash", "the update"),
    ],
)
def test_failures_are_explained(client, claude, mode, words):
    claude.go_wrong(mode)
    row = run(client, paste(client))
    assert row["status"] == "failed" and row["result"] is None
    assert row["error"] and words in row["error"]
    assert "inside the app" not in row["error"]


def test_ticks_are_saved(client, claude):
    row = run(client, paste(client))
    assert client.put(f"/api/breakdowns/{row['id']}/checked", json={"checked": ["forget-0"]}).status_code == 204
    assert client.get(f"/api/breakdowns/{row['id']}").json()["checked"] == ["forget-0"]


def view(client, breakdown_id, lens):
    res = client.post(f"/api/breakdowns/{breakdown_id}/views", json={"lens": lens})
    assert res.status_code == 202, res.text
    for _ in range(200):
        row = client.get(f"/api/views/{res.json()['id']}").json()
        if row["status"] != "running":
            return row
        time.sleep(0.02)
    raise AssertionError("view never finished")


def test_every_teacher_has_a_file_and_a_button(client):
    teachers = [t["key"] for t in client.get("/api/teachers").json()]
    assert sorted(teachers) == sorted(p.stem for p in (engine.PROMPTS / "teachers").glob("*.md"))
    assert {"readings", *teachers} == set(ViewRequest.model_json_schema()["properties"]["lens"]["enum"])


def test_views_are_written_once_and_kept_apart(client, claude):
    row = run(client, paste(client), role="Kabir", language="hinglish")
    assert client.get(f"/api/breakdowns/{row['id']}/views").json() == []
    readings, meisner = view(client, row["id"], "readings"), view(client, row["id"], "meisner")
    assert len(readings["result"]["readings"]) == 2 and meisner["result"]["exercises"]
    before = len(claude.requests)
    assert view(client, row["id"], "meisner")["id"] == meisner["id"]
    assert len(claude.requests) == before
    asked = claude.requests[-1]["content"]
    assert "Sanford Meisner" in asked[1]["text"] and "Stella Adler" not in asked[1]["text"]
    assert "<breakdown>" in asked[1]["text"] and "Hinglish" in asked[1]["text"] and "Suno." in asked[0]["text"]
    assert "<teacher>" not in claude.requests[-2]["content"][1]["text"]
    assert {v["lens"] for v in client.get(f"/api/breakdowns/{row['id']}/views").json()} == {"readings", "meisner"}


def test_text_that_was_escaped_twice_is_cleaned():
    assert engine.tidy({"a": ['Bolo \\"Haan.\\"\\n\\nPhir ruko.'], "at": 3}) == {"a": ['Bolo "Haan."\n\nPhir ruko.'], "at": 3}


def test_a_failed_view_can_be_tried_again(client, claude):
    row = run(client, paste(client))
    claude.go_wrong("limit")
    failed = view(client, row["id"], "adler")
    assert failed["status"] == "failed" and failed["error"]
    claude.go_wrong("ok")
    assert view(client, row["id"], "adler")["status"] == "done"
    assert len(client.get(f"/api/breakdowns/{row['id']}/views").json()) == 1
    assert client.post(f"/api/breakdowns/{row['id']}/views", json={"lens": "someone"}).status_code == 422


def learn(client, script_id):
    res = client.post(f"/api/scripts/{script_id}/partner")
    assert res.status_code == 202, res.text
    for _ in range(200):
        row = client.get(f"/api/partners/{res.json()['id']}").json()
        if row["status"] != "running":
            return row
        time.sleep(0.02)
    raise AssertionError("partner never finished")


def test_partner_keeps_the_scripts_own_words(client, claude):
    text = (Path(__file__).parent.parent / "samples/kiraya.txt").read_text()
    script_id = paste(client, text)
    assert client.get(f"/api/scripts/{script_id}/partner").json() is None
    row = learn(client, script_id)
    lines = row["result"]["lines"]
    speech = [line for line in lines if line["kind"] == "speech"]
    dialogue = [b["text"] for b in client.get(f"/api/scripts/{script_id}").json()["blocks"] if b["type"] == "dialogue"]
    assert [line["text"] for line in speech] == dialogue
    assert speech[0]["speaker"] == "SUDHA" and speech[0]["say"].startswith("अंदर")
    assert speech[4]["say"] == speech[4]["text"]  # nothing came back for this one, so it is read as written
    assert row["result"]["voices"] == [{"name": "SUDHA", "sounds": "woman"}, {"name": "VIKRAM", "sounds": "man"}]
    before = len(claude.requests)
    assert learn(client, script_id)["id"] == row["id"] == client.get(f"/api/scripts/{script_id}/partner").json()["id"]
    assert len(claude.requests) == before


def test_partner_reads_a_pdf(client, claude):
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(612, 792)
    writer.write(out)
    script_id = client.post("/api/scripts/upload", files={"file": ("a.pdf", out.getvalue())}).json()["id"]
    result = learn(client, script_id)["result"]
    assert [(line["kind"], line["speaker"]) for line in result["lines"]][2:] == [("speech", "SUDHA"), ("aside", ""), ("speech", "VIKRAM")]
    assert claude.requests[-1]["content"][0]["type"] == "document"
    assert client.delete(f"/api/scripts/{script_id}").status_code == 204


def test_partner_says_when_a_script_is_too_long_or_fails(client, claude):
    long = paste(client, "\n\n".join(f"MEERA\nLine {i}." for i in range(301)))
    assert "too long" in client.post(f"/api/scripts/{long}/partner").json()["detail"]
    script_id = paste(client)
    claude.go_wrong("limit")
    assert learn(client, script_id)["status"] == "failed"
    claude.go_wrong("ok")
    assert learn(client, script_id)["status"] == "done"


def test_delete_removes_script_breakdowns_and_file(client, claude):
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(612, 792)
    writer.write(out)
    script_id = client.post("/api/scripts/upload", files={"file": ("a.pdf", out.getvalue())}).json()["id"]
    row = run(client, script_id)
    assert client.delete(f"/api/scripts/{script_id}").status_code == 204
    assert client.get(f"/api/scripts/{script_id}").status_code == 404
    assert client.get(f"/api/breakdowns/{row['id']}").status_code == 404
    assert not list(db.UPLOADS.glob(f"{script_id}*"))


def test_work_cut_off_by_a_restart_is_marked_failed(client):
    script_id = paste(client)
    row_id = db.insert("breakdowns", script_id=script_id, role="", language="english", notes="", status="running")
    db.init()
    assert db.get("breakdowns", row_id)["status"] == "failed"


def test_bad_upload_message_reaches_the_screen(client):
    res = client.post("/api/scripts/upload", files={"file": ("a.pages", b"x")})
    assert res.status_code == 400 and "Export To" in res.json()["detail"]


def test_other_host_names_are_refused(client):
    assert client.get("/api/scripts", headers={"host": "evil.example"}).status_code == 400


def write(client, files=None, text="", **brief):
    brief = {"about": "a scooter, a wedding", "look_up": False, **brief}
    res = client.post("/api/monologues", data={"brief": json.dumps(brief), "reference_text": text}, files=files)
    assert res.status_code == 202, res.text
    return settle(client, res.json()["id"])


def settle(client, monologue_id):
    for _ in range(200):
        full = client.get(f"/api/pieces/{monologue_id}").json()
        if full["drafts"][0]["status"] != "running":
            return full
        time.sleep(0.02)
    raise AssertionError("draft never finished")


@pytest.mark.parametrize("kind", ["monologues", "scenes"])
def test_sample_notes_point_at_real_lines(client, kind):
    sample = next(m for m in client.get(f"/api/{kind}").json() if m["brief"].get("is_sample"))
    result = client.get(f"/api/pieces/{sample['id']}").json()["drafts"][0]["result"]
    for note in result["notes"]:
        assert note["quote"] in result["paragraphs"][note["at"] - 1]["text"]


def test_monologue_brief_reaches_the_writer(client, claude):
    full = write(client, gender="Woman", speaking_to="Her father", language="hindi", minutes=5, text="An old speech")
    assert full["drafts"][0]["status"] == "done", full["drafts"][0]["error"]
    assert full["title"] == "Petrol"
    reference, ask = (part["text"] for part in claude.requests[0]["content"])
    assert "An old speech" in reference
    for words in ("a scooter, a wedding", "Woman", "Her father", "Devanagari", "about 600 spoken words"):
        assert words in ask


def test_revision_carries_the_draft_and_feedback(client, claude):
    first = write(client)
    parent = first["drafts"][0]["id"]
    url = f"/api/pieces/{first['id']}/drafts"
    for request in ("Make it funnier", "Shorter ending"):
        parent = client.post(url, json={"parent_id": parent, "request": request}).json()["id"]
        full = settle(client, first["id"])
    assert [d["request"] for d in full["drafts"]] == ["Shorter ending", "Make it funnier", ""]
    ask = claude.requests[-1]["content"][-1]["text"]
    order = [ask.index(x) for x in ('<draft number="1">', "Make it funnier", '<draft number="2">', "Shorter ending")]
    assert order == sorted(order)
    assert client.post(url, json={"parent_id": parent, "request": " "}).status_code == 400


def test_online_lookup_feeds_the_writer_and_keeps_sources(client, claude):
    full = write(client, look_up=True)
    assert full["reference"]["sources"] == [{"title": "Dholak players", "url": "https://example.com/dholak"}]
    assert "paid by the hour" in claude.requests[1]["content"][-1]["text"]


def test_monologue_goes_ahead_when_lookup_fails(client, claude):
    claude.go_wrong("no_search")
    full = write(client, look_up=True)
    assert full["drafts"][0]["status"] == "done" and full["reference"]["lookup_failed"]


def test_pdf_reference_is_sent_whole_and_deleted_with_the_monologue(client, claude):
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(612, 792)
    writer.write(out)
    full = write(client, files={"file": ("ref.pdf", out.getvalue())})
    assert claude.requests[0]["content"][0]["type"] == "document"
    assert client.delete(f"/api/pieces/{full['id']}").status_code == 204
    assert client.get(f"/api/drafts/{full['drafts'][0]['id']}").status_code == 404
    assert not list(db.UPLOADS.glob(f"{full['id']}*"))


def test_monologue_can_become_a_script(client, claude):
    draft = write(client)["drafts"][0]
    script_id = client.post(f"/api/drafts/{draft['id']}/script").json()["id"]
    script = client.get(f"/api/scripts/{script_id}").json()
    assert script["characters"] == ["SAMEER"] and script["blocks"][2]["type"] == "dialogue"


def test_monologue_needs_a_subject(client):
    assert client.post("/api/monologues", data={"brief": "{}"}).status_code == 400


def test_other_websites_cannot_post_here(client):
    res = client.post("/api/monologues", data={"brief": "{}"}, headers={"origin": "https://evil.example"})
    assert res.status_code == 403


def test_phone_needs_the_key(client, monkeypatch):
    phone = TestClient(app, base_url="http://127.0.0.1", client=("192.168.1.50", 5000), follow_redirects=False)
    assert phone.get("/api/scripts").status_code == 403  # phone mode is off
    monkeypatch.setattr(access, "PHONE", True)
    monkeypatch.setattr(access, "wifi_address", lambda: "192.168.1.9")
    assert phone.get("/api/scripts").status_code == 403
    assert phone.get("/?key=wrong").status_code == 403
    link = client.get("/api/phone").json()["link"]
    assert link.startswith("http://192.168.1.9")
    assert phone.get("/" + link.split("/")[-1]).status_code == 303
    assert phone.get("/api/scripts").status_code == 200
    assert phone.get("/api/phone").status_code == 403


def test_trying_again_after_a_failed_start_looks_things_up_again(client, claude):
    claude.go_wrong("500")
    full = write(client, look_up=True)
    assert full["drafts"][0]["status"] == "failed"
    claude.go_wrong("ok")
    client.post(f"/api/pieces/{full['id']}/drafts", json={"parent_id": None})
    full = settle(client, full["id"])
    assert full["drafts"][0]["status"] == "done"
    assert full["reference"]["sources"] and not full["reference"]["lookup_failed"]


def test_only_a_claude_plan_is_used_never_the_console(client, claude, monkeypatch):
    claude.go_wrong("console")
    assert client.get("/api/status").json() == {"connected": False}
    claude.go_wrong("ok")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key-that-would-be-billed")
    assert run(client, paste(client))["status"] == "done"
    assert not [k for k in claude.requests[0]["env"] if k.startswith("ANTHROPIC")]


def write_scene(client, people=3, takes=3, **brief):
    brief = {"about": "a passport photo", "people": [{"who": f"Person {n}"} for n in range(people)], "takes": takes, "look_up": False, **brief}
    res = client.post("/api/scenes", data={"brief": json.dumps(brief)})
    assert res.status_code == 202, res.text
    return settle_all(client, res.json()["id"])


def settle_all(client, piece_id):
    for _ in range(300):
        full = client.get(f"/api/pieces/{piece_id}").json()
        if all(d["status"] != "running" for d in full["drafts"]):
            return full
        time.sleep(0.02)
    raise AssertionError("drafts never finished")


def test_scene_starts_with_several_different_drafts_and_one_lookup(client, claude):
    full = write_scene(client, look_up=True)
    assert [d["status"] for d in full["drafts"]] == ["done"] * 3
    asks = [r["content"][-1]["text"] for r in claude.requests]
    assert len(asks) == 4  # one lookup, then three drafts
    assert len({ask for ask in asks[1:]}) == 3
    assert all("How many people: 3" in ask and "Person 2: Person 1" in ask for ask in asks)
    assert all("paid by the hour" in ask for ask in asks[1:])
    assert full["id"] not in [m["id"] for m in client.get("/api/monologues").json()]


@pytest.mark.parametrize("people", [1, 4])
def test_scene_is_for_two_or_three_people(client, claude, people):
    res = client.post("/api/scenes", data={"brief": json.dumps({"about": "x", "people": [{}] * people})})
    assert res.status_code == 400


def test_scene_draft_and_situation_can_be_changed(client, claude):
    full = write_scene(client, people=2, takes=1)
    url, parent = f"/api/pieces/{full['id']}/drafts", full["drafts"][0]["id"]
    assert client.post(url, json={"parent_id": parent}).status_code == 400
    assert client.post(url, json={"parent_id": parent, "situation": "It is now a railway platform."}).status_code == 202
    full = settle_all(client, full["id"])
    assert full["drafts"][0]["result"]["title"] == "Passport Size, again"
    ask = claude.requests[-1]["content"][-1]["text"]
    assert ask.index('<draft number="1">') < ask.index("It is now a railway platform.")


def test_scene_can_become_a_script(client, claude):
    draft = write_scene(client, takes=1)["drafts"][0]
    script = client.get(f"/api/scripts/{client.post(f'/api/drafts/{draft["id"]}/script').json()['id']}").json()
    assert script["characters"] == ["IRFAN", "AMMI", "GUPTA JI"]
    assert [b["type"] for b in script["blocks"][:4]] == ["scene", "action", "character", "dialogue"]


def test_older_data_gains_scenes_without_losing_monologues(client):
    before = [m["id"] for m in client.get("/api/monologues").json()]
    with db.connect() as con:
        con.execute("ALTER TABLE monologues DROP COLUMN kind")
    db.init()
    assert before == [m["id"] for m in db.pieces("monologue") if m["id"] in before]


# ---------- Character interview ----------


def begin_interview(client):
    script_id = paste(client, "SUDHA\nUske kamre ki chaabi bhi isi mein hai?\n\nVIKRAM\nHaan.")
    breakdown_id = run(client, script_id)["id"]
    url = f"/api/breakdowns/{breakdown_id}/interview"
    assert client.get(url).json()["interview"] is None
    started = client.post(url, json={"language": "hinglish"})
    assert started.status_code == 202, started.text
    return url, asked(client, started.json()["id"]), script_id


def asked(client, interview_id):
    for _ in range(300):
        full = client.get(f"/api/interviews/{interview_id}").json()
        if full["status"] != "running" and all(q["status"] != "running" for q in full["questions"]):
            return full
        time.sleep(0.02)
    raise AssertionError("the question never came")


def reply(client, full, **body):
    res = client.post(f"/api/questions/{full['questions'][-1]['id']}/answer", json=body)
    assert res.status_code == 202, res.text
    return asked(client, full["id"])


def test_interview_asks_the_next_question_from_every_answer_so_far(client, claude):
    url, full, _ = begin_interview(client)
    assert "Ask me the first question." in claude.requests[-1]["content"][-1]["text"]
    full = reply(client, full, answer="A brass key with a red thread.")
    full = reply(client, full, outcome="smaller")
    text = claude.requests[-1]["content"][-1]["text"]
    assert "My answer: A brass key with a red thread." in text and "something much smaller" in text
    assert "Answered so far: 1" in text
    assert [q["outcome"] for q in full["questions"]] == ["answered", "smaller", ""]
    assert client.post(url, json={"language": "english"}).json()["id"] == full["id"]  # carries on, never starts over by itself


def test_interview_answer_is_safe_when_claude_fails(client, claude):
    _, full, _ = begin_interview(client)
    claude.go_wrong("offline")
    full = reply(client, full, answer="The blue wall.")
    assert full["questions"][0]["answer"] == "The blue wall." and full["questions"][1]["status"] == "failed"
    claude.go_wrong("ok")
    assert client.post(f"/api/interviews/{full['id']}/questions", json={"about": "hide"}).status_code == 202
    full = asked(client, full["id"])
    assert [q["status"] for q in full["questions"]] == ["done", "done"]
    assert "about this area next: hide" in claude.requests[-1]["content"][-1]["text"]


def test_interview_answers_can_be_changed_but_not_sent_twice(client, claude):
    _, full, _ = begin_interview(client)
    first = f"/api/questions/{full['questions'][0]['id']}/answer"
    assert client.put(first, json={"answer": "Too early"}).status_code == 409
    assert client.post(first, json={"answer": "  "}).status_code == 400
    full = reply(client, full, outcome="later")
    assert client.post(first, json={"answer": "Again"}).status_code == 409
    assert client.put(first, json={"answer": "Now I see it."}).status_code == 204
    q = client.get(f"/api/interviews/{full['id']}").json()["questions"][0]
    assert (q["answer"], q["outcome"]) == ("Now I see it.", "answered")


def test_interview_story_keeps_only_what_the_actor_said(client, claude):
    _, full, script_id = begin_interview(client)
    story = f"/api/interviews/{full['id']}/story"
    assert client.post(story).status_code == 409
    full = reply(client, full, answer="My mother tied a red thread on it.")
    assert client.post(story).status_code == 202
    full = asked(client, full["id"])
    assert full["status"] == "done" and full["result"]["answers"] == 1
    assert [k["words"] for k in full["result"]["carry"]] == ["a red thread"]
    assert full["questions"][0]["result"]["quote"] == ""  # those words aren't in this script
    assert client.delete(f"/api/scripts/{script_id}").status_code == 204
    assert client.get(f"/api/interviews/{full['id']}").status_code == 404


def test_question_can_be_shown_before_the_rest_of_it_has_arrived():
    from app.claude import before

    text = '{"heard": "He said \\"ways_in\\": no", "question": "What was in the bag?", "ways_in": {"see": "Lo'
    assert before(text, "ways_in") == {"heard": 'He said "ways_in": no', "question": "What was in the bag?"}
    assert before(text[:60], "ways_in") is None


# ---------- Actioning ----------


def begin_actions(client, text="SUDHA\nBaith.\n\nVIKRAM\nNahi, theek hai. Aunty, woh kiraya...\n\nRAVI\nKya hua?\n\nVIKRAM\nKuch nahi."):
    script_id = paste(client, text)
    breakdown_id = run(client, script_id)["id"]
    url = f"/api/breakdowns/{breakdown_id}/actions"
    row = client.post(url, json={"speaker": "VIKRAM", "want": "to leave"})
    assert row.status_code == 201, row.text
    return url, row.json(), script_id


def reviewed(client, actions_id):
    for _ in range(300):
        row = client.get(f"/api/actions/{actions_id}").json()
        if row["status"] != "running":
            return row
        time.sleep(0.02)
    raise AssertionError("the coach never answered")


def test_actioning_divides_only_my_lines_into_thoughts(client, claude):
    url, row, _ = begin_actions(client)
    asked_before = len(claude.requests)
    assert [(t["text"], t["to"]) for t in row["thoughts"]] == [("Nahi, theek hai.", "SUDHA"), ("Aunty, woh kiraya...", "SUDHA"), ("Kuch nahi.", "RAVI")]
    assert client.post(url, json={"speaker": "VIKRAM"}).json()["id"] == row["id"]  # never starts over by itself
    assert len(claude.requests) == asked_before  # dividing the lines uses none of the plan
    sheet = client.get(url).json()
    assert sheet["speaker"] == "VIKRAM" and sheet["cues"][1]["text"].startswith("Nahi") and sheet["cues"][1]["at"] == 4


def test_actioning_coach_sees_only_new_verbs(client, claude):
    _, row, script_id = begin_actions(client)
    url = f"/api/actions/{row['id']}"
    assert client.post(f"{url}/review").status_code == 409  # nothing chosen yet
    row["thoughts"][0]["verb"], row["thoughts"][1]["verb"] = " hansana ", "udaas hona"
    assert client.put(url, json={"want": "to leave", "thoughts": row["thoughts"]}).status_code == 204
    assert client.post(f"{url}/review").status_code == 202
    done = reviewed(client, row["id"])
    first, second = (t["id"] for t in row["thoughts"][:2])
    assert set(done["result"]["notes"]) == {first, second}  # a note for a line that isn't there is dropped
    assert done["result"]["notes"][first]["verb"] == "hansana" and done["result"]["opposite"]["id"] == first
    assert "these numbers: 1, 2." in claude.requests[-1]["content"][-1]["text"]
    assert client.post(f"{url}/review").status_code == 409
    done["thoughts"][1]["verb"] = "taalna"
    client.put(url, json={"want": "", "thoughts": done["thoughts"]})
    claude.go_wrong("offline")
    client.post(f"{url}/review")
    failed = reviewed(client, row["id"])
    assert failed["status"] == "failed" and failed["thoughts"][1]["verb"] == "taalna" and first in failed["result"]["notes"]
    assert "these numbers: 2." in claude.requests[-1]["content"][-1]["text"]
    assert client.delete(f"/api/scripts/{script_id}").status_code == 204
    assert client.get(url).status_code == 404


def test_actioning_needs_to_know_which_part_is_mine(client, claude):
    from app.actions import part_of

    assert part_of("Vikram (V.O.)", ["SUDHA", "VIKRAM"]) == "VIKRAM"
    assert part_of("Vikram Sharma", ["SUDHA", "VIKRAM"]) == "VIKRAM"
    assert part_of("The tenant", ["SUDHA", "VIKRAM"]) == ""
    url = f"/api/breakdowns/{run(client, paste(client))['id']}/actions"
    assert client.post(url, json={"speaker": "NOBODY"}).status_code == 400


def test_actioning_a_pdf_uses_the_lines_the_partner_listed(client, claude):
    out = io.BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=200, height=200)
    pdf.write(out)
    script_id = client.post("/api/scripts/upload", files={"file": ("a.pdf", out.getvalue())}).json()["id"]
    url = f"/api/breakdowns/{run(client, script_id)['id']}/actions"
    assert client.get(url).json()["cues"] is None  # nobody has read its lines yet
    client.post(f"/api/scripts/{script_id}/partner")
    for _ in range(300):
        sheet = client.get(url).json()
        if sheet["cues"]:
            break
        time.sleep(0.02)
    assert sheet["speakers"] and sheet["beats"] == []
    row = client.post(url, json={"speaker": sheet["speakers"][0]}).json()
    assert row["thoughts"]
