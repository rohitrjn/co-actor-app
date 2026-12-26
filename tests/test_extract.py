import io

import pytest
from docx import Document
from pypdf import PdfWriter

from app import extract

FDX = """<?xml version="1.0" encoding="UTF-8"?>
<FinalDraft DocumentType="Script" Version="5"><Content>
<Paragraph Type="Scene Heading"><Text>INT. ROOM - DAY</Text></Paragraph>
<Paragraph Type="Character"><Text>हाथीराम </Text></Paragraph>
<Paragraph Type="Dialogue"><Text>तो बात </Text><Text Style="Bold">उस समय की है</Text></Paragraph>
<Paragraph><DualDialogue>
<Paragraph Type="Character"><Text>ANU (CONT'D)</Text></Paragraph>
<Paragraph Type="Parenthetical"><Text>(softly)</Text></Paragraph>
<Paragraph Type="Dialogue"><Text>Haan.</Text></Paragraph>
</DualDialogue></Paragraph>
<Paragraph Type="Action"><Text></Text></Paragraph>
</Content><TitlePage><Content><Paragraph><Text>Not the script</Text></Paragraph></Content></TitlePage></FinalDraft>"""


def types(blocks):
    return [b["type"] for b in blocks]


def test_final_draft_keeps_hindi_dual_dialogue_and_order():
    got = extract.extract("a.fdx", FDX.encode())
    assert types(got["blocks"]) == [
        "scene", "character", "dialogue", "character", "parenthetical", "dialogue",
    ]
    assert got["blocks"][2]["text"] == "तो बात उस समय की है"
    assert got["characters"] == ["हाथीराम", "ANU"]


def test_final_draft_rejects_entity_bombs():
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><FinalDraft><Content>&a;</Content></FinalDraft>'
    with pytest.raises(extract.ScriptError):
        extract.extract("a.fdx", bomb.encode())


def test_capital_cues_join_wrapped_dialogue():
    got = extract.from_text("EXT. RUINS - NIGHT\n\nAMAN\nKyu, kya hua\nnind nahi aa rahi?\n\nHe waits.\n\nSHREYA (V.O.)\nAa rahi hai.")
    assert types(got["blocks"]) == ["scene", "character", "dialogue", "action", "character", "dialogue"]
    assert got["blocks"][2]["text"] == "Kyu, kya hua nind nahi aa rahi?"
    assert got["characters"] == ["AMAN", "SHREYA"]


def test_name_colon_style_in_hindi():
    got = extract.from_text("सूरज : साल भर ले लो\n\nडोम: हो गया?\n\nसूरज : चलो कोई नहीं\n\nडोम: हाँ")
    assert got["characters"] == ["सूरज", "डोम"]
    assert types(got["blocks"]) == ["character", "dialogue"] * 4


def test_a_single_colon_is_not_a_speaker():
    got = extract.from_text("Note to self: be early.\n\nHe walks in.")
    assert got["characters"] == []


def test_docx():
    doc = Document()
    for line in ("INT. HALL - DAY", "", "MEERA", "Suno.", "", "KABIR", "Bolo."):
        doc.add_paragraph(line)
    out = io.BytesIO()
    doc.save(out)
    assert set(extract.extract("a.docx", out.getvalue())["characters"]) == {"MEERA", "KABIR"}


def test_pdf_counts_pages_and_is_not_shown_as_text():
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_blank_page(612, 792)
    out = io.BytesIO()
    writer.write(out)
    got = extract.extract("a.pdf", out.getvalue())
    assert (got["kind"], got["pages"], got["blocks"]) == ("pdf", 2, [])


def test_pdf_role_suggestions_skip_page_furniture_and_garbled_hindi():
    page = "KHANDHAR\nby someone\n\nNAZIYA\nSuno.\n\n(CONTINUED)\n2.\n\nCONTINUED: (2)\nSHOAIB\nBolo.\n\nQधान\nहाँ\n\n"
    assert extract._pdf_roles(page + "NAZIYA\nHaan.\n\nSHOAIB\nNahi.\n") == ["NAZIYA", "SHOAIB"]


@pytest.mark.parametrize(
    "name,data,words",
    [
        ("a.pages", b"x", "Export To > PDF"),
        ("a.exe", b"x", "isn't supported"),
        ("a.txt", b"", "empty"),
        ("a.txt", b"  \n ", "no text"),
        ("a.pdf", b"not a pdf", "damaged"),
        ("a.docx", b"not a docx", "damaged"),
        ("a.fdx", b"<broken", "damaged"),
    ],
)
def test_bad_files_get_a_useful_message(name, data, words):
    with pytest.raises(extract.ScriptError, match=words):
        extract.extract(name, data)
