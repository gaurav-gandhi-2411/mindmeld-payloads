"""Fail unless a commit only adds new daily puzzles: new files, listed after the published ones.

    python ci/check_only_adds.py BASE HEAD

Used by .github/workflows/generate-set.yml before it pushes. validate_payloads.py alone would allow
changes to published days that have not been played yet, which is right for a reviewed fix.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

NEW_DAY = re.compile(r"(en|hi-en)/(\d{4}-\d{2}-\d{2})\.json\.gz")
REGULAR_FILE = "100644"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def problems(base: str, head: str) -> list[str]:
    """Every change that is not a new day; empty when the commit only adds."""
    found: list[str] = []
    added: set[str] = set()
    for line in git("diff", "--raw", "--no-renames", "--no-abbrev", base, head).splitlines():
        meta, path = line.split("\t", 1)
        mode, status = meta.split()[1], meta.split()[4]
        if status == "A" and mode == REGULAR_FILE and NEW_DAY.fullmatch(path):
            added.add(path)
        elif (status, mode, path) != ("M", REGULAR_FILE, "manifest.json"):
            found.append(f"{path}: only new days and manifest.json may change ({status}, {mode})")
    old, new = (json.loads(git("show", f"{ref}:manifest.json")) for ref in (base, head))
    listed: set[str] = set()
    if old["langs"].keys() != new["langs"].keys():
        found.append("manifest.json: the languages changed")
        return found
    for lang, section in old["langs"].items():
        published, days = section["days"], new["langs"][lang]["days"]
        if days[: len(published)] != published:
            found.append(f"manifest.json: a published {lang} day was changed or removed")
        later = days[len(published) :]
        if any(d["date"] <= published[-1]["date"] for d in later):
            found.append(f"manifest.json: a new {lang} day is not after the last published one")
        listed |= {d["file"] for d in later}
    if listed != added:
        found.append("manifest.json: the new days listed are not the files added")
    return found


def main() -> int:
    if found := problems(*sys.argv[1:3]):
        print(*(f"::error::{p}" for p in found[:20]), f"{len(found)} problem(s)", sep="\n")
        return 1
    print("only new days were added")
    return 0


if __name__ == "__main__":
    sys.exit(main())
