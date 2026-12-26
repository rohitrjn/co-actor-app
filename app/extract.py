"""Turn an uploaded script into numbered blocks the app can show and Claude can cite.

A block is {"type": ..., "text": ...} where type is one of
scene, action, character, parenthetical, dialogue, transition.

PDFs are the exception. Devanagari PDFs come out scrambled as plain text, so the
PDF itself is sent to Claude and shown to the actor; its extracted text is only
used to suggest role names.
"""

import io
import logging
import re
from collections import Counter
from pathlib import Path

import defusedxml.ElementTree as ET
from defusedxml.common import DefusedXmlException
from docx import Document
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)  # it warns about every odd font

MAX_BYTES = 20 * 1024 * 1024  # base64 grows a PDF by a third; the API takes 32 MB
MAX_PDF_PAGES = 600
SUPPORTED = {".pdf", ".fdx", ".docx", ".txt", ".md", ".fountain"}

SCENE = re.compile(r"^\s*(INT|EXT|INT\.?/EXT|I/E)[\s./]", re.I)
TRANSITION = re.compile(r"^\s*(CUT TO|FADE (IN|OUT)|DISSOLVE TO|SMASH CUT)\b.*$", re.I)
CUE_SUFFIX = re.compile(r"\s*\((?:CONT['’]?D|V\.?O\.?|O\.?S\.?|O\.?C\.?|MORE)\)\s*", re.I)
COLON_CUE = re.compile(r"^\s*([^\s:\[\(][^:\[\(]{0,28}?)\s*:\s*(.*)$")
NOT_A_NAME = {"END", "THE END", "CONTINUED", "MORE", "TITLE", "CREDITS", "BLACK", "NOTE"}


class ScriptError(ValueError):
    """The upload can't be used; the message is shown to the actor as is."""


def extract(filename: str, data: bytes) -> dict:
    """Return {"kind", "blocks", "characters", "pages"} for an uploaded file."""
    ext = Path(filename).suffix.lower()
    if ext == ".pages":
        raise ScriptError(
            "Pages files can't be read directly. In Pages, choose File > Export To > PDF, "
            "then upload the PDF."
        )
    if ext not in SUPPORTED:
        raise ScriptError(
            "This file type isn't supported. Upload a PDF, Final Draft (.fdx), Word (.docx) "
            "or text file."
        )
    if len(data) > MAX_BYTES:
        raise ScriptError("This file is over 20 MB. Upload a smaller version, or only your scenes.")
    if not data:
        raise ScriptError("This file is empty.")

    if ext == ".pdf":
        return _from_pdf(data)
    if ext == ".fdx":
        blocks = _from_fdx(data)
    elif ext == ".docx":
        blocks = parse_text(_docx_text(data))
    else:
        blocks = parse_text(_decode(data))
    return _finish(blocks)


def from_text(text: str) -> dict:
    return _finish(parse_text(text))


def _finish(blocks: list[dict]) -> dict:
    if not blocks:
        raise ScriptError("There is no text in this script.")
    return {"kind": "text", "blocks": blocks, "characters": characters_in(blocks), "pages": 0}


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace")


# ---------- Final Draft ----------

FDX_TYPES = {
    "Scene Heading": "scene",
    "Character": "character",
    "Dialogue": "dialogue",
    "Parenthetical": "parenthetical",
    "Transition": "transition",
}


def _from_fdx(data: bytes) -> list[dict]:
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ScriptError("This Final Draft file is damaged and can't be opened.") from exc
    content = root.find("Content")
    if content is None:
        raise ScriptError("This Final Draft file has no script in it.")

    blocks: list[dict] = []

    def walk(parent):
        for para in parent.findall("Paragraph"):
            dual = para.find("DualDialogue")
            if dual is not None:
                walk(dual)
                continue
            text = "".join("".join(t.itertext()) for t in para.findall("Text")).strip()
            if text:
                blocks.append({"type": FDX_TYPES.get(para.get("Type"), "action"), "text": text})

    walk(content)
    return blocks


# ---------- Word ----------


def _docx_text(data: bytes) -> str:
    try:
        return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    except Exception as exc:  # python-docx raises several unrelated types on bad files
        raise ScriptError("This Word file is damaged and can't be opened.") from exc


# ---------- PDF ----------


def _from_pdf(data: bytes) -> dict:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ScriptError("This PDF is password protected. Upload a copy without a password.")
        pages = len(reader.pages)
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:60])
    except ScriptError:
        raise
    except Exception as exc:  # pypdf raises many unrelated types on malformed files
        raise ScriptError("This PDF is damaged and can't be opened.") from exc
    if pages > MAX_PDF_PAGES:
        raise ScriptError(f"This PDF has {pages} pages. The limit is {MAX_PDF_PAGES}.")
    return {"kind": "pdf", "blocks": [], "characters": _pdf_roles(text), "pages": pages}


def _pdf_roles(text: str) -> list[str]:
    """Role suggestions from PDF text, which also holds titles, page headers and garbled Hindi."""
    counts = _count_cues(parse_text(text))
    if any(count > 1 for count in counts.values()):
        counts = Counter({name: count for name, count in counts.items() if count > 1})
    garbled = re.compile(r"[A-Za-z][\u0900-\u097F]|[\u0900-\u097F][A-Za-z]")
    return [name for name, _ in counts.most_common(12) if not garbled.search(name)]


# ---------- Plain text ----------


def parse_text(text: str) -> list[dict]:
    """Read screenplay layout out of plain text.

    Handles both common styles: a NAME on its own line in capitals, and
    "Name: line", which is how most Hindi scripts are typed.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    colon_names = Counter(
        m.group(1).strip() for line in lines if not SCENE.match(line) and (m := COLON_CUE.match(line))
    )
    speakers = {name for name, count in colon_names.items() if count >= 2 and name.upper() not in NOT_A_NAME}

    blocks: list[dict] = []
    speaking = False  # inside a speech, until a blank line

    def add(kind: str, value: str, join: bool = False):
        if join and blocks and blocks[-1]["type"] == kind:
            blocks[-1]["text"] += " " + value
        else:
            blocks.append({"type": kind, "text": value})

    gap = True
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            speaking, gap = False, True
            continue
        colon = COLON_CUE.match(line)
        if SCENE.match(line):
            add("scene", line)
            speaking = False
        elif TRANSITION.match(line):
            add("transition", line)
            speaking = False
        elif colon and colon.group(1).strip() in speakers:
            add("character", colon.group(1).strip())
            if colon.group(2):
                add("dialogue", colon.group(2).strip())
            speaking = True
        elif _is_caps_cue(line) and i + 1 < len(lines) and lines[i + 1].strip():
            add("character", line)
            speaking = True
        elif speaking and line.startswith("(") and line.endswith(")"):
            add("parenthetical", line)
        elif speaking:
            add("dialogue", line, join=True)
        else:
            add("action", line, join=not gap)
        gap = False
    return blocks


def _is_caps_cue(line: str) -> bool:
    name = CUE_SUFFIX.sub("", line).strip()
    return (
        1 < len(name) <= 32
        and name.upper() == name
        and name.lower() != name  # has cased letters, so not Devanagari or digits
        and len(name.split()) <= 4
        and name[0].isalpha()
        and name[-1] not in ".!?…:,-–—"
        and re.split(r"[:(]", name)[0].strip() not in NOT_A_NAME
    )


def characters_in(blocks: list[dict]) -> list[str]:
    """Speaking roles, most lines first."""
    return [name for name, _ in _count_cues(blocks).most_common(12)]


def _count_cues(blocks: list[dict]) -> Counter:
    counts: Counter = Counter()
    for block, following in zip(blocks, blocks[1:]):
        if block["type"] == "character" and following["type"] in ("dialogue", "parenthetical"):
            name = CUE_SUFFIX.sub("", block["text"]).strip(" :")
            if name:
                counts[name.upper()] += 1
    return counts


def numbered(blocks: list[dict]) -> str:
    """The script as Claude sees it: every block carries the number the app uses."""
    return "\n".join(f"[{i}] ({b['type']}) {b['text']}" for i, b in enumerate(blocks, 1))
