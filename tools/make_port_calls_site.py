"""Two test briefs for the port calls screenshots (#207): one day with ships, the same day with port calls.

    python tools/make_port_calls_site.py <out dir>

Writes `<out dir>/ships/2026-12-31.json` and `<out dir>/port-calls/2026-12-31.json`, each a folder of
briefs for `python -m haven.render --briefs`. Both are the published 11 Dec 2026 brief re-dated to
31 Dec (the ship snapshot's times too, so it does not read as an older snapshot), without its
correction: the same items and status, so their pages differ only where the owner listed (#207):

- `ships/`: the ships as read on 11 Dec, as a brief before the end date shows them;
- `port-calls/`: no ships, and `port_calls` from PortWatch's recorded answer of 11 Dec
  (tests/recorded/portwatch_port1114_2026-12-11.json), as a brief from the end date on shows them.

Test pages only: never published, no network.
"""

from __future__ import annotations

import copy
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from haven import portwatch  # noqa: E402  (after the path)
from haven.fetch import Response  # noqa: E402

SOURCE = PROJECT_DIR / "data" / "briefs" / "2026-12-11.json"
RECORDED = PROJECT_DIR / "tests" / "recorded" / "portwatch_port1114_2026-12-11.json"
DAY, NEW_DAY = "2026-12-11", "2026-12-31"


class Recorded:
    """Answers the one PortWatch request with the recorded answer."""

    def fetch(self, url):
        return Response(url=url, status=200, headers={}, body=RECORDED.read_bytes())


def main(out: Path) -> int:
    brief = json.loads(SOURCE.read_text(encoding="utf-8"))
    brief.update(date=NEW_DAY, built_at=brief["built_at"].replace(DAY, NEW_DAY), corrections=[])
    with_ships = copy.deepcopy(brief)
    for key in ("snapshot_start", "snapshot_end"):
        with_ships["ships"][key] = with_ships["ships"][key].replace(DAY, NEW_DAY)
    with_port_calls = copy.deepcopy(brief)
    with_port_calls["ships"] = None
    read = portwatch.read_port_calls(Recorded(), datetime.fromisoformat(brief["built_at"]))
    assert read.snapshot is not None, read.failures
    with_port_calls["port_calls"] = read.snapshot
    for name, data in (("ships", with_ships), ("port-calls", with_port_calls)):
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{NEW_DAY}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out / 'ships'} and {out / 'port-calls'}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python tools/make_port_calls_site.py <out dir>")
    sys.exit(main(Path(sys.argv[1])))
