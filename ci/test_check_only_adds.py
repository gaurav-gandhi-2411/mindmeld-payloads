"""Tests for ci/check_only_adds.py. Stdlib unittest: python -m unittest discover -s ci"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_only_adds as coa  # noqa: E402


def entry(lang: str, day: str) -> dict:
    return {"date": day, "file": f"{lang}/{day}.json.gz", "bytes": 1}


class OnlyAdds(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        coa.git("init", "-q")
        self.manifest = {"langs": {}}
        for lang in ("en", "hi-en"):
            Path(lang).mkdir()
            self.manifest["langs"][lang] = {"days": []}
            self.add_day(lang, "2027-06-14")
            self.add_day(lang, "2027-06-15")
        self.commit()

    def add_day(self, lang: str, day: str) -> None:
        Path(f"{lang}/{day}.json.gz").write_bytes(b"x")
        self.manifest["langs"][lang]["days"].append(entry(lang, day))

    def commit(self) -> None:
        Path("manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        coa.git("add", "-A")
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", *who, "commit", "-q", "-m", "x"], check=True, capture_output=True)

    def found(self) -> str:
        self.commit()
        return "\n".join(coa.problems("HEAD~1", "HEAD"))

    def test_new_days_pass(self) -> None:
        self.add_day("en", "2027-06-16")
        self.add_day("hi-en", "2027-06-16")
        self.assertEqual(self.found(), "")

    def test_a_changed_published_day_fails(self) -> None:
        self.add_day("en", "2027-06-16")
        Path("en/2027-06-15.json.gz").write_bytes(b"changed")
        self.assertIn("en/2027-06-15.json.gz: only new days", self.found())

    def test_a_deleted_day_or_another_file_fails(self) -> None:
        self.add_day("en", "2027-06-16")
        Path("en/2027-06-14.json.gz").unlink()
        Path("ci").mkdir()
        Path("ci/validate_payloads.py").write_text("", encoding="utf-8")
        found = self.found()
        self.assertIn("en/2027-06-14.json.gz: only new days", found)
        self.assertIn("ci/validate_payloads.py: only new days", found)

    def test_a_symlink_fails(self) -> None:
        self.add_day("en", "2027-06-16")
        self.commit()
        blob = coa.git("rev-parse", "HEAD:manifest.json").strip()
        coa.git("update-index", "--add", "--cacheinfo", f"120000,{blob},en/2027-06-17.json.gz")
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", *who, "commit", "-q", "-m", "link"], check=True, capture_output=True)
        self.assertIn("en/2027-06-17.json.gz: only new days", "\n".join(coa.problems("HEAD~1", "HEAD")))

    def test_a_shortened_manifest_fails(self) -> None:
        self.manifest["langs"]["hi-en"]["days"] = self.manifest["langs"]["hi-en"]["days"][:1]
        self.assertIn("something other than the new days changed", self.found())

    def test_a_removed_archive_flag_or_a_changed_field_fails(self) -> None:
        for change in (
            lambda m: m["langs"]["en"]["days"][0].update(archive=False),
            lambda m: m["langs"]["en"].update(model="other"),
            lambda m: m.update(v=2),
        ):
            old = json.loads(json.dumps(self.manifest))
            change(self.manifest)
            self.assertIn("something other than the new days changed", self.found())
            self.manifest = old
            self.commit()

    def test_a_wrong_or_repeated_new_entry_fails(self) -> None:
        self.add_day("en", "2027-06-16")
        self.manifest["langs"]["en"]["days"][-1]["file"] = "hi-en/2027-06-16.json.gz"
        self.assertIn("a new en entry has a wrong file or extra fields", self.found())
        self.add_day("hi-en", "2027-06-16")
        self.manifest["langs"]["hi-en"]["days"].append(entry("hi-en", "2027-06-16"))
        self.assertIn("the new hi-en days are not after", self.found())

    def test_the_command_fails_on_a_problem_and_on_an_unusable_manifest(self) -> None:
        def run() -> int:
            command = [sys.executable, coa.__file__, "HEAD~1", "HEAD"]
            return subprocess.run(command, capture_output=True, check=False).returncode

        self.add_day("en", "2027-06-16")
        self.commit()
        self.assertEqual(run(), 0)
        Path("en/2027-06-15.json.gz").write_bytes(b"changed")
        self.commit()
        self.assertNotEqual(run(), 0)
        Path("manifest.json").unlink()
        coa.git("add", "-A")
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", *who, "commit", "-q", "-m", "x"], check=True, capture_output=True)
        self.assertNotEqual(run(), 0)

    def test_an_executable_manifest_fails(self) -> None:
        self.add_day("en", "2027-06-16")
        self.commit()
        coa.git("update-index", "--chmod=+x", "manifest.json")
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", *who, "commit", "-q", "-m", "x"], check=True, capture_output=True)
        self.assertIn("manifest.json: only new days", "\n".join(coa.problems("HEAD~1", "HEAD")))

    def test_an_unlisted_file_or_an_earlier_day_fails(self) -> None:
        Path("en/2027-06-16.json.gz").write_bytes(b"x")
        self.add_day("hi-en", "2027-06-13")
        found = self.found()
        self.assertIn("the new days listed are not the files added", found)
        self.assertIn("the new hi-en days are not after the last published one", found)

    def test_a_removed_language_fails(self) -> None:
        del self.manifest["langs"]["hi-en"]
        self.assertIn("the languages changed", self.found())


if __name__ == "__main__":
    unittest.main()
