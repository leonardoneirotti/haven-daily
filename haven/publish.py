"""Commit the day's data straight to main (spec §5.1 "Writing to main", issue #26).

`python -m haven.publish` runs in the daily job right after `python -m haven.run` wrote today's
three files. It:

1. checks the checkout is on `main` (a manual run started on another branch must never push that
   branch's code to `main`);
2. stages **only `data/`** (`git add --all -- data`), so the job can never commit code;
3. checks what is staged: **only new files under `data/`** (the runner writes each day once and
   never edits an earlier one, §6.1) and **exactly one new brief**, whose date names the commit.
   Anything else, even something staged by an earlier step, stops it before committing.
   **One exception** (#207): the last trigger's ships retry (haven/ships_now.py) changes today's
   published brief, and only this change is accepted: `"ships"` from null to a snapshot plus exactly
   one new correction, everything else identical, today's brief (Amsterdam date) and no other file;
4. commits as `github-actions[bot]`, message `Brief YYYY-MM-DD (automatic)` (the ships retry:
   `Brief YYYY-MM-DD: ships added (automatic)`);
5. `git pull --rebase --autostash origin main` (the owner may have pushed a correction at the
   same moment; `--autostash` so a stray change outside `data/` can't block it), then
   `git push origin HEAD:main`; if either fails, once more. A second failure fails the job:
   the brief is then not on `main`, so the next trigger builds the day again.

**A dry run** (`--dry-run-branch dry-run/<run id>`, the workflow's `dry_run` input, owner 24 Nov
2026): the same checks of what is staged (2-3), then a commit "Brief YYYY-MM-DD (dry run, not
published)" pushed to that new branch only. Step 1 is skipped (a dry run may run a branch's code,
checked out at its commit), and so is the rebase on main (5): it never touches main. Only a branch
name `dry-run/<letters, digits, . _ ->` is accepted.

Git's own messages go to the job log only; nothing here reaches the public page.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Callable
from zoneinfo import ZoneInfo

__all__ = ["BOT_EMAIL", "BOT_NAME", "PublishError", "Published", "main", "publish"]

PROJECT_DIR = Path(__file__).resolve().parent.parent
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"  # GitHub's own address for the bot
BRANCH = "main"
ATTEMPTS = 2  # the push, plus one retry
# Who the commit is from. Also given to the rebase, which rewrites our commit and so needs a
# committer too (the job's checkout has no git user set up).
AS_BOT = ("-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}")

Git = Callable[[list[str], Path], subprocess.CompletedProcess]
DRY_RUN_BRANCH = re.compile(r"dry-run/[A-Za-z0-9][A-Za-z0-9._-]*")  # a new throwaway branch, never main


class PublishError(RuntimeError):
    """Nothing (more) was pushed; the message says why."""


@dataclass(frozen=True)
class Published:
    day: str
    files: tuple[str, ...]
    attempts: int


def _today() -> date:
    """Today in Amsterdam (as haven.clock, kept here so the publish job needs only the standard library)."""
    return datetime.now(ZoneInfo("Europe/Amsterdam")).date()


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def _git(git: Git, repo: Path, *args: str) -> str:
    done = git(list(args), repo)
    if done.returncode != 0:
        raise PublishError(f"git {args[0]} failed: {_last_line(done.stderr)}")
    return done.stdout


def _last_line(text: str) -> str:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return lines[-1].strip() if lines else "no message"


def publish(repo: Path = PROJECT_DIR, git: Git = run_git, dry_run_branch: str | None = None) -> Published:
    """Commit today's new data files as the bot and push them to main, or on a dry run to the branch
    `dry_run_branch` only. Raises PublishError."""
    repo = Path(repo)
    if dry_run_branch is not None:
        if not DRY_RUN_BRANCH.fullmatch(dry_run_branch) or ".." in dry_run_branch:
            raise PublishError(f"a dry run pushes only to a branch named dry-run/<id>, not {dry_run_branch!r}")
    else:
        branch = _git(git, repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch != BRANCH:
            raise PublishError(f"the checkout is on {branch!r}, not {BRANCH!r}: the brief is only ever pushed from main")

    if not (repo / "data").is_dir():
        raise PublishError("nothing new in data/ to commit (no data/ folder)")
    _git(git, repo, "add", "--all", "--", "data")
    try:
        staged = _git(git, repo, "diff", "--cached", "--name-status", "--no-renames")
        ships_added = _ships_added(git, repo, staged)
        day, files = ships_added or _check_staged(staged)
    except PublishError:
        git(["reset", "-q", "--", "data"], repo)  # unstage again; the files stay on disk for the log
        raise
    what = f"Brief {day}: ships added" if ships_added else f"Brief {day}"

    if dry_run_branch is not None:
        _git(git, repo, *AS_BOT, "commit", "-q", "-m", f"{what} (dry run, not published)")
        _git(git, repo, "push", "origin", f"HEAD:refs/heads/{dry_run_branch}")
        return Published(day=day, files=files, attempts=1)

    _git(git, repo, *AS_BOT, "commit", "-q", "-m", f"{what} (automatic)")

    problem = ""
    for attempt in range(1, ATTEMPTS + 1):
        pulled = git([*AS_BOT, "pull", "--rebase", "--autostash", "origin", BRANCH], repo)
        if pulled.returncode != 0:
            git(["rebase", "--abort"], repo)
            problem = f"git pull --rebase failed: {_last_line(pulled.stderr)}"
            continue
        pushed = git(["push", "origin", f"HEAD:{BRANCH}"], repo)
        if pushed.returncode == 0:
            return Published(day=day, files=files, attempts=attempt)
        problem = f"git push failed: {_last_line(pushed.stderr)}"
    raise PublishError(f"tried twice, the brief is not on {BRANCH}: {problem}")


def _ships_added(git: Git, repo: Path, name_status: str) -> tuple[str, tuple[str, ...]] | None:
    """(the day, the one path) if the only staged change is the ships retry's (#207) on today's brief,
    None if the change is not an edited brief at all (the normal checks then decide). An edited brief
    that is anything more than ships added plus one correction is refused."""
    staged = [line.split("\t", 1) for line in name_status.splitlines() if line.strip()]
    if len(staged) != 1 or staged[0][0] != "M":
        return None
    path = PurePosixPath(staged[0][1])
    if path.parent != PurePosixPath("data/briefs") or path.suffix != ".json":
        return None
    day = path.stem

    def refuse(why: str) -> PublishError:
        return PublishError(f"data/briefs/{day}.json was changed, and {why}: the morning job only adds ships "
                            "to today's brief after a failed ship read; nothing committed")

    if day != _today().isoformat():
        raise refuse(f"it is not today's brief ({_today().isoformat()})")
    try:
        old = json.loads(_git(git, repo, "show", f"HEAD:{path}"))
        new = json.loads(_git(git, repo, "show", f":{path}"))
    except ValueError:
        raise refuse("it is not valid JSON") from None
    if not (isinstance(old, dict) and isinstance(new, dict)):
        raise refuse("it is not a brief")
    if "ships" not in old or old["ships"] is not None:
        raise refuse("it had ships already")
    if not isinstance(new.get("ships"), dict) or not new["ships"].get("vessels"):
        raise refuse("it has no ship snapshot now")
    before, after = old.get("corrections") or [], new.get("corrections") or []
    if len(after) != len(before) + 1 or after[:-1] != before or not isinstance(after[-1], dict) \
            or set(after[-1]) != {"at", "note"}:
        raise refuse("it does not add exactly one correction")
    rest = {"ships", "corrections"}
    if {k: v for k, v in old.items() if k not in rest} != {k: v for k, v in new.items() if k not in rest}:
        raise refuse("more than its ships changed")
    return day, (str(path),)


def _check_staged(name_status: str) -> tuple[str, tuple[str, ...]]:
    """(the brief's date, the staged paths) if only new data/ files with one new brief are staged."""
    staged = [line.split("\t", 1) for line in name_status.splitlines() if line.strip()]
    if not staged:
        raise PublishError("nothing new in data/ to commit")
    outside = [path for _, path in staged if PurePosixPath(path).parts[:1] != ("data",)]
    if outside:
        raise PublishError(f"staged files outside data/, nothing committed: {', '.join(outside)}")
    changed = [f"{status} {path}" for status, path in staged if status != "A"]
    if changed:
        raise PublishError("the morning job only adds new files, but these were changed or removed, "
                           f"nothing committed: {', '.join(changed)}")
    briefs = sorted(path for _, path in staged
                    if PurePosixPath(path).parent == PurePosixPath("data/briefs") and path.endswith(".json"))
    if len(briefs) != 1:
        found = ", ".join(PurePosixPath(path).stem for path in briefs) or "none"
        raise PublishError(f"expected exactly one new brief in data/briefs/, found {found}; nothing committed")
    return PurePosixPath(briefs[0]).stem, tuple(path for _, path in staged)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m haven.publish", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run-branch", help="a dry run: push to this new dry-run/<id> branch, never to main")
    args = parser.parse_args(argv)
    try:
        result = publish(dry_run_branch=args.dry_run_branch)
    except PublishError as error:
        print(f"Publish: {error}", file=sys.stderr)
        return 1
    tries = "" if result.attempts == 1 else f" (after {result.attempts} tries)"
    target = args.dry_run_branch or BRANCH
    print(f"Pushed the brief for {result.day} to {target}{tries}: {', '.join(result.files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
