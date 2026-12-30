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
    if old["langs"].keys() != new["langs"].keys():
        found.append("manifest.json: the languages changed")
        return found
    listed: list[str] = []
    for lang, section in old["langs"].items():
        count, days = len(section["days"]), new["langs"][lang]["days"]
        later, new["langs"][lang]["days"] = days[count:], days[:count]
        dates = [d.get("date", "") for d in later]
        if dates != sorted(set(dates)) or min(dates, default="9") <= section["days"][-1]["date"]:
            found.append(f"manifest.json: the new {lang} days are not after the last published one")
        for entry in later:
            file = f"{lang}/{entry.get('date')}.json.gz"
            if entry != {"date": entry.get("date"), "file": file, "bytes": entry.get("bytes")}:
                found.append(f"manifest.json: a new {lang} entry has a wrong file or extra fields")
            listed.append(file)
    # What is left of the new manifest must be the old one.
    if {**new, "generated_at": 0} != {**old, "generated_at": 0}:
        found.append("manifest.json: something other than the new days changed")
    if sorted(listed) != sorted(added):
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
