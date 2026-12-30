import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_fidelity  # noqa: E402
import check_redlines  # noqa: E402


class RedlineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = self.root / "intake.json"
        self.pins = self.root / "pins.json"
        self.put("profile.md", "Active voice")
        self.put("audience.md", "Readers")
        self.put("tali.fidelity.json", json.dumps({
            "sources_root": "source", "voices": {"plain": "final"}, "skeletons_dir": "facts"
        }))
        self.rows = []
        for n in range(1, 4):
            text = f"Item {n} waits 25 seconds only when online."
            self.put(f"source/{n}.md", text)
            self.put(f"draft/{n}.md", "Please note. " + text)
            self.put(f"final/{n}.md", text)
            self.put(f"review/{n}.md", f"Test approval record {n}")
            self.put(f"facts/{n}.skeleton.md", "## Qualifiers\n- Q1: only when online\n")
            self.rows.append({"document": f"{n}.md", "id": f"R{n}", "rule": "remove-preamble",
                              "class": "voice-rule change", "status": "approved",
                              "draft": f"draft/{n}.md", "approval": f"review/{n}.md"})
        self.write_round()

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def write_round(self, **changes):
        data = dict(voice="plain", audience="audience.md", profile="profile.md",
                    rows=self.rows, coverage="full")
        self.put("intake.json", json.dumps({**data, **changes}))

    def invoke(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = check_redlines.main([str(self.manifest), *map(str, args)])
        self.assertEqual(status, expected, err.getvalue())
        self.assertNotIn("25 seconds", out.getvalue() + err.getvalue())
        return json.loads(out.getvalue()) if not expected else None

    def capture(self):
        self.put("pins.json", json.dumps(self.invoke("--capture")))

    def check(self, **kwargs):
        return self.invoke("--pins", self.pins, "--holdout", "3.md", **kwargs)

    def test_two_independent_documents_and_held_out_third(self):
        self.capture()
        snapshot = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.check()
        self.assertEqual(result["review_only"], ["remove-preamble"])
        self.assertEqual(result["checks"]["R3"], "held out")
        self.assertEqual(result["independent_sources"]["remove-preamble"], 2)
        self.assertEqual({p: p.read_bytes() for p in snapshot}, snapshot)
        self.assertEqual(set(snapshot), {p for p in self.root.rglob("*") if p.is_file()})

    def test_excluded_edits_do_not_count(self):
        for kind in check_redlines.CLASSES - {"voice-rule change"}:
            with self.subTest(kind=kind):
                self.rows[0]["class"] = kind
                self.write_round()
                self.capture()
                self.assertEqual(self.check()["review_only"], [])

    def test_approval_does_not_transfer_when_any_evidence_changes(self):
        self.capture()
        for name in ("source/1.md", "final/1.md", "draft/1.md", "review/1.md",
                     "facts/1.skeleton.md", "profile.md", "audience.md", "tali.fidelity.json"):
            with self.subTest(file=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                self.assertEqual(self.check()["review_only"], [])
                path.write_bytes(original)

    def test_holdout_and_duplicate_sources_never_prove_recurrence(self):
        for folder in ("source", "draft", "final"):
            shutil.copyfile(self.root / folder / "1.md", self.root / folder / "2.md")
        self.capture()
        result = self.check()
        self.assertEqual(result["review_only"], [])
        self.assertEqual(result["independent_sources"]["remove-preamble"], 1)

    def test_drift_disqualifies_the_document_for_other_rules(self):
        for n in (1, 2):
            shutil.copyfile(self.root / f"draft/{n}.md", self.root / f"draft/second-{n}.md")
            self.rows.append({**self.rows[n - 1], "id": f"S{n}", "rule": "second",
                              "draft": f"draft/second-{n}.md"})
        self.write_round()
        self.capture()
        self.assertIn("second", self.check()["review_only"])
        self.put("draft/1.md", "Item 1 waits 25 seconds.")
        result = self.check()
        self.assertEqual(result["review_only"], [])
        self.assertEqual(result["checks"]["S1"], "mixed document")

    def test_stale_protected_phrase_stops_capture(self):
        cfg = json.loads((self.root / "tali.fidelity.json").read_bytes())
        cfg["fidelity"] = {"documents": {"1.md": ["Please note."], "2.md": ["Please note."]}}
        self.put("tali.fidelity.json", json.dumps(cfg))
        with self.assertRaises(check_fidelity.ConfigError):
            check_fidelity.check(check_fidelity.load_config(str(self.root / "tali.fidelity.json")))
        self.invoke("--capture", expected=2)
        cfg["fidelity"] = {"all": ["unrelated shared term"], "documents": {"1.md": ["waits"]}}
        self.put("tali.fidelity.json", json.dumps(cfg))
        self.capture()
        self.assertEqual(self.check()["review_only"], ["remove-preamble"])

    def test_invalid_pins_cannot_trigger_capture_or_emit_new_evidence(self):
        self.capture()
        valid = json.loads(self.pins.read_bytes())
        for invalid in (None, False, [], {}, {**valid, "pairs": {"R1": None}},
                        {**valid, "scope": "bad"}, {**valid, "subjects": []}):
            with self.subTest(pins=invalid):
                self.put("pins.json", json.dumps(invalid))
                self.check(expected=2)

    def test_fidelity_repair_cannot_be_labeled_style(self):
        for edit in ("Item 1 waits 26 seconds only when online.", "Item 1 waits 25 seconds.",
                     "Item 1 waits 25 seconds only when online. Add 5 seconds."):
            with self.subTest(edit=edit):
                self.put("draft/1.md", edit)
                self.capture()
                result = self.check()
                self.assertEqual(result["checks"]["R1"], "fidelity change")
                self.assertEqual(result["review_only"], [])

    def test_status_blocks_even_if_two_other_rows_match(self):
        self.capture()
        for flag in ("withdrawn", "declined", "contradicted"):
            self.rows[2]["status"] = flag
            self.write_round()
            self.assertEqual(self.check()["review_only"], [])
        self.rows.pop()
        self.write_round()
        self.check(expected=2)

    def test_one_mixed_document_cannot_seed_a_rule(self):
        self.rows.append({**self.rows[0], "id": "extra", "rule": "units", "class": "fact correction"})
        self.write_round()
        self.capture()
        self.assertEqual(self.check()["review_only"], [])

    def test_non_style_rows_must_use_canonical_paths_too(self):
        self.rows.append({**self.rows[0], "id": "other", "rule": "terms",
                          "class": "fact correction", "document": "./1.md"})
        self.write_round()
        self.invoke("--capture", expected=2)

    def test_exclude_an_aliased_source_even_under_another_name(self):
        shutil.copyfile(self.root / "source/1.md", self.root / "source/copy.md")
        self.rows.append({**self.rows[0], "id": "other", "rule": "terms",
                          "class": "mixed", "document": "copy.md"})
        self.write_round()
        self.capture()
        self.assertEqual(self.check()["review_only"], [])

    def test_same_label_cannot_join_a_meaning_change_to_a_style_edit(self):
        self.put("draft/1.md", "Item 1 skips 25 seconds only when online.")
        self.capture()
        result = self.check()
        self.assertEqual(result["inconsistent_edits"], ["remove-preamble"])
        self.assertEqual(result["review_only"], [])
        self.assertNotIn("skips", json.dumps(result))

    def test_two_exact_replacements_with_different_surrounding_text(self):
        for n in (1, 2):
            self.put(f"draft/{n}.md", f"Item {n} waits for 25 seconds only when online.")
        self.capture()
        self.assertEqual(self.check()["review_only"], ["remove-preamble"])
        self.put("draft/1.md", "Item 1 waits about 25 seconds only when online.")
        self.capture()
        self.assertEqual(self.check()["review_only"], [])

    def test_replay_identical_rows_once_and_refuse_conflicts(self):
        self.capture()
        initial = self.check()
        self.write_round(rows=self.rows * 2)
        self.assertEqual(initial, self.check())
        self.write_round(rows=[*self.rows, {**self.rows[0], "status": "withdrawn"}])
        self.invoke("--capture", expected=2)

    def test_reject_unsafe_paths_or_unexpected_authority(self):
        self.write_round(coverage="selective")
        self.invoke("--capture", expected=2)
        self.write_round(publish=True)
        self.invoke("--capture", expected=2)
        for name in ("../secret.md", "/private.md", "a/../1.md"):
            self.rows[0]["document"] = name
            self.write_round()
            self.invoke("--capture", expected=2)

    def test_handbook_round_catches_a_qualifier_repair_after_the_final_passes(self):
        shutil.copytree(ROOT / "examples" / "handbook", self.root, dirs_exist_ok=True)
        cfg = check_fidelity.load_config(str(self.root / "tali.fidelity.json"))
        self.assertTrue(all(not r["missing"] for r in check_fidelity.check(cfg)))
        doc = (self.root / "voices/plain/overview.md").read_text(encoding="utf-8")
        self.assertIn("exactly one of three support tiers", doc)
        self.put("draft/1.md", doc.replace("exactly one of three support tiers", "a tier"))
        self.rows[0]["document"] = "overview.md"
        self.write_round(rows=self.rows[:1], audience="audiences.md", profile="voice-profile.md")
        self.capture()
        result = self.invoke("--pins", self.pins, "--holdout", "guides/setup.md")
        self.assertEqual(result["checks"]["R1"], "fidelity change")
        self.assertEqual(result["review_only"], [])

    def test_qualifier_class_bitemporal_cutoff_withdrawal_lineage_f11_and_f12(self):
        # F02: qualifier counts as factual and never enters style examples.
        self.rows[0]["class"] = "qualifier"
        self.write_round(voice_version="v1.0")
        self.capture()
        res_q = self.check()
        self.assertEqual(res_q["checks"]["R1"], "excluded")
        self.assertEqual(res_q["review_only"], [])

        # F06: bi-temporal cutoff requires BOTH effective_at and recorded_at <= as_of.
        self.rows[0]["class"] = "voice-rule change"
        self.rows[0]["effective_at"] = "2026-12-20T00:00:00Z"
        self.rows[0]["recorded_at"] = "2026-12-20T00:00:00Z"
        self.rows[1]["effective_at"] = "2026-12-19T00:00:00Z"
        self.rows[1]["recorded_at"] = "2026-12-25T00:00:00Z"  # backdated after cutoff!
        self.rows[2]["effective_at"] = "2026-12-20T00:00:00Z"
        self.rows[2]["recorded_at"] = "2026-12-20T00:00:00Z"
        self.write_round(voice_version="v1.0")
        self.capture()
        before_hashes = {
            p.relative_to(self.root).as_posix(): check_redlines.digest(p.read_bytes())
            for p in sorted(self.root.rglob("*"))
            if p.is_file()
        }
        at_22 = self.invoke("--pins", self.pins, "--holdout", "3.md", "--as-of", "2026-12-22T00:00:00Z")
        self.assertEqual(at_22["checks"]["R2"], "after cutoff")
        self.assertEqual(at_22["review_only"], [])

        # F06: withdrawal emits explicit withdrawal_lineage for downstream Masq invalidation.
        self.rows[1]["status"] = "withdrawn"
        self.write_round(voice_version="v1.0")
        withdrawn = self.invoke("--pins", self.pins, "--holdout", "3.md", "--as-of", "2026-12-22T00:00:00Z")
        self.assertEqual(withdrawn["withdrawal_lineage"]["withdrawn_ids"], ["R2"])
        self.assertIn("remove-preamble", withdrawn["withdrawal_lineage"]["blocked_rules"])

        # F11: negative authority-separation hash check (profile, audience, config, approvals, sources, finals unchanged).
        for protected_rel in ("profile.md", "audience.md", "tali.fidelity.json", "review/1.md", "source/1.md", "final/1.md"):
            self.assertEqual(
                check_redlines.digest((self.root / protected_rel).read_bytes()),
                before_hashes[protected_rel],
            )

        # F12: clean-room byte-absence check on pilot files.
        for rel in ("tools/check_redlines.py", "docs/redline-check.md"):
            content = (ROOT / rel).read_text(encoding="utf-8")
            for forbidden in ("article-template.md", "03-style.md", "shareable-marketing-skills"):
                self.assertNotIn(forbidden, content)
