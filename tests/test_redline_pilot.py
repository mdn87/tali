"""Offline T1 controls. Intake rows and approvals here are synthetic."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_redlines as redlines  # noqa: E402


DOCS = ("overview.md", "guides/setup.md", "policy/data-handling.md")
STAMP = "2026-12-20T10:00:00Z"
FREEZE = "2026-12-21T10:00:00Z"
AFTER = "2026-12-22T10:00:00Z"


class RedlinePilot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "round"
        shutil.copytree(ROOT / "examples" / "handbook", self.root)
        self.manifest = self.root / "intake.json"
        self.rows = []
        for i, doc in enumerate(DOCS):
            final = (self.root / "voices/plain" / doc).read_text(encoding="utf-8")
            draft, approval = f"draft-{i}.md", f"test-approval-{i}.md"
            (self.root / draft).write_text("Please note. " + final, encoding="utf-8")
            (self.root / approval).write_text(f"Synthetic control {i}", encoding="utf-8")
            self.rows.append({"id": f"R{i}", "document": doc, "rule": "preamble", "draft": draft,
                              "approval": approval, "class": "voice-rule change", "status": "approved",
                              "effective_at": STAMP, "recorded_at": STAMP})
        self.data = dict(voice="plain", profile="voice-profile.md", audience="audiences.md",
                         coverage="full", voice_version="test-1", rows=self.rows)
        self.save()

    def save(self):
        self.manifest.write_text(json.dumps(self.data), encoding="utf-8")

    def inspect(self, **kwargs):
        def snapshot():
            return {p: redlines.digest(p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        try:
            result = redlines.inspect(self.manifest, pilot=True, **kwargs)
            output = json.dumps(result)
            for private in ("Please note", "Synthetic control", "handbook", "draft-", "setup.md"):
                self.assertNotIn(private, output)
            return result
        finally:
            self.assertEqual(before, snapshot())

    def test_all_three_held_out_sources_and_all_excluded_classes(self):
        for i, held in enumerate(DOCS):
            with self.subTest(holdout=i):
                pins = self.inspect()
                result = self.inspect(pins=pins, holdout=held, as_of=FREEZE)
                self.assertEqual(result["review_only"], ["preamble"])
                self.assertEqual(result["independent_sources"], {"preamble": 2})
                self.assertEqual(result["checks"][f"R{i}"], "held out")
                self.assertEqual(result["pilot"], {
                    "unique_redlines": 3, "check_counts": {"held out": 1, "matched": 2},
                    "scope_matches": True, "recurring_rules": 1,
                })
                row = self.rows[(i + 1) % len(DOCS)]
                for kind in sorted(redlines.CLASSES - {"voice-rule change"}):
                    with self.subTest(exclusion=kind):
                        row["class"] = kind
                        self.save()
                        control = self.inspect(pins=self.inspect(), holdout=held, as_of=FREEZE)
                        self.assertEqual(control["review_only"], [])
                        self.assertLessEqual(control["independent_sources"]["preamble"], 1)
                row["class"] = "voice-rule change"
                self.save()

    def test_require_version_times_and_cutoff_without_retroactive_approval(self):
        pins = self.inspect()
        with self.assertRaisesRegex(ValueError, "cutoff"):
            self.inspect(pins=pins, holdout=DOCS[2])
        for obj, key in [(self.data, "voice_version"), (self.rows[0], "effective_at"),
                         (self.rows[1], "recorded_at")]:
            old = obj.pop(key)
            self.save()
            with self.assertRaises(ValueError):
                self.inspect()
            obj[key] = old
        self.data["voice_version"] = "test-2"
        self.save()
        result = self.inspect(pins=pins, holdout=DOCS[2], as_of=FREEZE)
        self.assertFalse(result["pilot"]["scope_matches"])
        self.assertFalse(result["review_only"])

    def test_future_decisions_do_not_leak_but_withdrawals_take_immediate_effect(self):
        row = self.rows[2]
        row.update(status="declined", recorded_at=AFTER)
        self.save()
        pins = self.inspect()
        def view():
            return self.inspect(pins=pins, holdout=DOCS[2], as_of=FREEZE)
        result = view()
        self.assertEqual(result["checks"]["R2"], "after cutoff")
        self.assertEqual(result["review_only"], ["preamble"])
        self.assertFalse(self.inspect(pins=pins, holdout=DOCS[2], as_of=AFTER)["review_only"])
        row["status"] = "withdrawn"
        self.save()
        result = view()
        self.assertFalse(result["review_only"])
        withdrawn = result["withdrawal_lineage"]["withdrawal_revisions"]
        self.assertRegex(withdrawn["R2"], r"^[0-9a-f]{64}$")
        self.assertEqual(view()["withdrawal_lineage"]["withdrawal_revisions"], withdrawn)
        row["recorded_at"] = "2026-12-23T10:00:00Z"
        self.save()
        self.assertNotEqual(view()["withdrawal_lineage"]["withdrawal_revisions"], withdrawn)

    def test_actual_qualifier_repair_is_excluded_even_when_mislabeled(self):
        draft = self.root / self.rows[2]["draft"]
        text = draft.read_text(encoding="utf-8")
        self.assertIn("reduces exposure but is not a sandbox", text)
        draft.write_text(text.replace("reduces exposure but is not a sandbox", "reduces exposure"),
                         encoding="utf-8")
        result = self.inspect(pins=self.inspect(), holdout=DOCS[0], as_of=FREEZE)
        self.assertEqual(result["checks"]["R2"], "fidelity change")
        self.assertFalse(result["review_only"])
