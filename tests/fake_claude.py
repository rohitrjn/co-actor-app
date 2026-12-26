#!/usr/bin/env python3
"""A stand-in for Claude Code: same options, same output, no sign-in and no use of anyone's plan.

The app runs this instead of `claude` when COACTOR_CLAUDE points here. In the TMPDIR folder, `mode` picks
what goes wrong and `requests` collects what the app sent.
"""

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = Path(os.environ["TMPDIR"])
MODE = (FOLDER / "mode").read_text() if (FOLDER / "mode").exists() else "ok"
DELAY = float((FOLDER / "delay").read_text()) if (FOLDER / "delay").exists() else 0


def say(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def finish(output=None, **extra):
    say(**({"type": "result", "subtype": "success", "is_error": False, "result": "", "stop_reason": "end_turn",
            "usage": {"input_tokens": 1200, "output_tokens": 3400}, "structured_output": output} | extra))
    sys.exit(1 if extra.get("is_error") else 0)


def main():
    args = sys.argv[1:]
    if args[:2] == ["auth", "status"]:
        method = {"console": "oauth_token", "signed_out": "none"}.get(MODE, "claude.ai")
        print(json.dumps({"loggedIn": method != "none", "authMethod": method}))
        return
    message = json.loads(sys.stdin.readline())["message"]
    keys = sorted(k for k in os.environ if k.startswith(("ANTHROPIC", "CLAUDE")))
    with (FOLDER / "requests").open("a") as f:
        f.write(json.dumps({"args": args, "content": message["content"], "env": keys, "cwd": os.listdir()}) + "\n")

    searching = args[args.index("--tools") + 1] == "WebSearch"
    failed = {
        "login": (401, "Please run /login"), "429": (429, "Rate limited"), "500": (500, "Internal server error"),
        "credit": (400, "Credit balance is too low"), "limit": (429, "You've hit your limit · resets 9pm"),
        "offline": (None, "Unable to connect to API"),
    }
    if MODE == "crash":
        sys.exit("unknown option")
    if MODE in failed or (searching and MODE == "no_search"):
        status, text = failed.get(MODE, (400, "web search is off"))
        finish(is_error=True, api_error_status=status, result=text)
    if MODE == "refusal":
        finish(stop_reason="refusal")
    if searching:
        say(type="user", message={"content": [{"type": "tool_result", "content": "Dholak players https://example.com/dholak"}]})
        finish({"notes": "A dholak player is paid by the hour.", "sources": [
            {"title": "Dholak players", "url": "https://example.com/dholak"}, {"title": "Made up", "url": "https://example.com/invented"}]})

    schema = args[args.index("--json-schema") + 1]
    if "paragraphs" in schema:
        kind = "scene" if "speaker" in json.loads(schema)["$defs"].get("SceneParagraph", {}).get("properties", {}) else "monologue"
        output = json.loads((ROOT / f"samples/{kind}.json").read_text())["result"]
        if "<draft" in message["content"][-1]["text"]:
            output |= {"title": f"{output['title']}, again", "changes": "Ending chhota kiya."}
    elif '"voices"' in schema:
        output = json.loads((ROOT / "tests/partner.json").read_text())["listed" if '"speaker"' in schema else "spoken"]
    elif '"verdict"' in schema:
        output = json.loads((ROOT / "tests/actions.json").read_text())
    elif "ways_in" in schema or "still_open" in schema:
        output = json.loads((ROOT / "tests/interview.json").read_text())["question" if "ways_in" in schema else "story"]
    elif "first_look" in schema or "readings" in schema:
        output = json.loads((ROOT / "tests/views.json").read_text())["teacher" if "first_look" in schema else "readings"]
    else:
        output = json.loads((ROOT / "samples/kiraya_breakdown.json").read_text())
    if MODE == "schema":
        output = {"title": "Half"}
    text = json.dumps(output, ensure_ascii=False)
    for i in range(0, len(text), 400):
        say(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": text[i:i + 400]}})
        time.sleep(DELAY)
    finish(output)


main()
