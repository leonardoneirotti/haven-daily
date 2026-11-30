"""Permission records in a public repo (#181, owner, 30 Nov 2026).

Each file in docs/permissions/ keeps who replied (organisation and role, or team: no personal names),
the date, a short summary of the reply, the one key permission sentence quoted, and the conditions.
Never the full email, an email address or a phone number. The repo is public.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RECORDS = sorted((ROOT / "docs" / "permissions").glob("*.md"))
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")

FROM = {
    "rtv-rijnmond": "Sales, Marketing and Communications Manager, RTV Rijnmond",
    "meteoalarm": "the MeteoAlarm Team",
    "aisstream": "the AISstream Team",
}


def test_there_are_six_records():
    assert len(RECORDS) == 6


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.name)
def test_a_record_has_who_the_date_a_summary_and_the_conditions(path):
    text = path.read_text(encoding="utf-8")
    sender = next(v for k, v in FROM.items() if k in path.name)
    assert f"- **From:** {sender}\n" in text            # a role or a team, never a person's name
    assert re.search(r"- \*\*Date:\*\* \d{1,2} November 2026\n", text)
    assert "## Their reply, in short\n" in text
    assert "## Their conditions\n" in text


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.name)
def test_a_record_quotes_one_key_sentence_and_nothing_more(path):
    text = path.read_text(encoding="utf-8")
    quoted = [line for line in text.splitlines() if line.startswith(">")]
    assert len(quoted) == 1, quoted
    sentence = quoted[0].lstrip("> ").strip()
    assert len(re.findall(r"[.!?](?:\s|$)", sentence)) == 1, sentence   # one sentence
    assert "**Key sentence:**" in text


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.name)
def test_a_record_has_no_email_address_phone_number_or_greeting(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    assert not re.search(r"(?:\+ ?\d{2}[ ()\d-]{8,}\d|\b0\d{1,3}[ -]\d{3}[ -]?\d{3,4}\b)", text)
    assert not re.search(r"^(?:> )?(?:Hi|Dear|Kind regards|Best regards|Met vriendelijke groet)\b", text, re.M)


def test_the_spec_records_the_rule():
    assert "**Permission records in a public repo** *(#181" in SPEC
