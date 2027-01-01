# Check an edit before treating it as a style example

Use this optional check when the same writing choice appears to recur. A correct final copy can hide a factual repair. For example, a draft may have dropped “only when online” and a reviewer may have restored it. That edit belongs with fidelity, even if the final copy passes every check.

## Record only what was reviewed

Keep the original intake, approvals and drafts in the private document workspace. Use the existing redline IDs. An agent can prepare the metadata below from the completed intake. Leave uncertain edits out of consideration. Do not infer approval from a file existing or a verifier passing. This pilot supports directory-based full copies with fact skeletons. Selective editions and branch-based rounds continue to use their existing procedures.

Store a local `intake.json` beside `tali.fidelity.json`. The config supplies the source, final voice copy and skeleton paths. Use relative paths inside that workspace. The profile and audience are files. An approval points to the current review record confirming the exact revision and edit. Use one rule ID for the same explicitly identified choice across independent documents.

```json
{
  "voice": "plain",
  "coverage": "full",
  "profile": "voice-profile.md",
  "audience": "audiences.md",
  "rows": [
    {
      "id": "R1", "document": "overview.md", "rule": "short-opening",
      "draft": "draft/overview.md", "approval": "review/batch.md",
      "class": "voice-rule change", "status": "approved"
    },
    {
      "id": "R2", "document": "guides/setup.md", "rule": "short-opening",
      "draft": "draft/guides/setup.md", "approval": "review/batch.md",
      "class": "voice-rule change", "status": "approved"
    }
  ]
}
```

Include the other edits on each document. Use a canonical relative path for every row, including excluded rows. An exclusion also applies to copies of the same source text. A fact correction, client convention, one-off phrasing, fidelity break, declined or mixed edit excludes the whole document from style evidence in this pilot. Record the class in lowercase as shown in the intake template. The status is approved, pending, withdrawn, declined or contradicted. Use opaque IDs without names or client details.

## Capture once and check again before comparison

After review, run these commands with Python 3.12 or newer. Use the path to the installed tool. Keep the printed pins with the round record. The first command binds the input files and the previously approved edit. Capture again only after a new review.

```sh
python tools/check_redlines.py intake.json --capture > pins.json
python tools/check_redlines.py intake.json --pins pins.json --holdout policy/data-handling.md
```

The second command reads current evidence and excludes the proposed next source. Use only the current output. A missing or invalid pin record cannot stand in for a fresh review. Exit 2 means the input is invalid or unavailable. Exit 0 means the check ran. An empty `review_only` list means no rule qualified. A listed ID is a question for the editor. Compare the example with the current voice spec, check semantic meaning, then follow the existing approval process for spec changes. This tool never emits excerpts, edits a profile or publishes a document.

## Limits and rollback

- Two distinct source texts must repeat the same edit and survive the same audience, profile and configuration check. Whitespace-only copies and repeated redlines count once. The checker strips shared leading and trailing words from each draft and final pair. It compares the complete remaining spans, including punctuation and case, without printing the wording. Different spans under one label appear in `inconsistent_edits` and suspend that rule. Check the meaning of each edit independently. Even two identical replacements can reverse meaning. A renamed revision with rewritten text can resemble a separate source.
- Decline, contradiction or withdrawal suspends that rule. Retain the row ID and set its status immediately. A changed revision cannot inherit approval or support a second rule on that document. A document-specific phrase missing from the source stops the check. Repair the evidence before trying again. Rerun before considering an example and discard previous reports. Do not restore older status records over withdrawals.
- Checks cover mechanically testable skeleton items, declared phrases, numbers, code and URLs. They cannot establish author identity, verify the approval's meaning, detect every semantic change or prove the writing improved. Keep the ordinary fidelity, distinction and audience reviews.
- Omit the check to return to the existing process. No training corpus, cross-workspace export or automatic reuse is created. Keep all local files under the original retention policy.

## Evaluate a versioned pilot

The optional `--pilot` flag distinguishes the pilot from exploratory checks of legacy rounds. Use the originally reviewed intake and pins. The intake must include an opaque `voice_version` for the round and timezone-aware `effective_at` and `recorded_at` timestamps for each active row. A withdrawal takes effect immediately, even for a historical check. Preserve it even if the original timestamps are missing.

For a new, genuinely approved round, use `--pilot` on the ordinary capture command. Store its output with the review record once. Never regenerate pins or invent dates to make existing evidence qualify. To compare a held-out document, substitute its actual path and the freeze time recorded for that comparison.

```sh
python tools/check_redlines.py intake.json --pilot --pins pins.json --holdout policy/data-handling.md --as-of 2026-12-30T12:00:00Z
```

The `pilot` summary counts unique rows, reasons for exclusion and rules surviving the two-source minimum. Its counts describe mechanical eligibility only. Confirm the current scope matches the original pins. In a historical comparison, a later decline or contradiction cannot influence the earlier result. Withdrawn IDs have a per-row revision digest under `withdrawal_lineage.withdrawal_revisions`. Recheck current status before use. A digest identifies the observed record and cannot prove that a local file was never rolled back.

Compare ordinary drafts with assisted drafts on the same held-out sources. Count repeat edits, paired wins, losses, ties and unknowns separately. Retain required qualifiers and check meaning independently. A factual regression stops the comparison. With no verified pairs, rates are undefined and the decision stays on hold. Never use test approvals, the handbook examples or a successful process exit as evidence of an editor's preferences.

See the [controlled pilot results](redline-pilot-evaluation.md).
