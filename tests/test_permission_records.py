"""Permission records in a public repo (#181; minimal since the owner's change of 1 Dec 2026).

Each file in docs/permissions/ says only: the organisation, the date, what is allowed and the
conditions. No email quotes, no names, no contact details. The file names stay: the code points to
them (the `ships_permission` switch in config/site.toml, RTV Rijnmond's `permission` line in
config/sources.toml).
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RECORDS = sorted((ROOT / "docs" / "permissions").glob("*.md"))
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")

ORGANISATION = {"rtv-rijnmond": "RTV Rijnmond", "meteoalarm": "MeteoAlarm", "aisstream": "aisstream.io"}


def test_there_are_six_records_and_the_code_finds_its_two():
    assert len(RECORDS) == 6
    names = {p.name for p in RECORDS}
    assert "2026-11-29-aisstream.md" in names and "2026-11-19-rtv-rijnmond.md" in names


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.name)
def test_a_record_says_only_organisation_date_what_is_allowed_and_the_conditions(path):
    text = path.read_text(encoding="utf-8")
    organisation = next(v for k, v in ORGANISATION.items() if k in path.name)
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines[0].startswith("# ")
    labels = re.findall(r"^- \*\*([A-Za-z]+):\*\*", text, re.M)
    assert labels == ["Organisation", "Date", "Allowed", "Conditions"], labels
    assert f"- **Organisation:** {organisation}\n" in text
    assert re.search(r"^- \*\*Date:\*\* \d{1,2} November 2026$", text, re.M)
    assert re.search(r"^  - \S", text, re.M)                       # at least one condition, indented under it
    assert len(lines) <= 16, len(lines)                              # minimal


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.name)
def test_a_record_has_no_quote_name_or_contact_detail(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"^>", text, re.M)                          # no email quotes
    assert "## " not in text and "|" not in text                     # no extra sections or tables
    for word in ("From:", "Team", "Manager", "Hi ", "Dear", "regards"):
        assert word not in text, word
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    assert not re.search(r"(?:\+ ?\d{2}[ ()\d-]{8,}\d|\b0\d{1,3}[ -]\d{3}[ -]?\d{3,4}\b)", text)


def test_the_spec_records_the_rule():
    assert "**Permission records in a public repo** *(#181" in SPEC
    rule = SPEC[SPEC.index("**Permission records in a public repo**"):][:600]
    assert "the organisation, the date, what is allowed and the conditions" in rule
