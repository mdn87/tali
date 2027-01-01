# Redline pilot evaluation, 31 December 2026

**Technical controls passed. Editorial benefit remains unverified.** The comparison below uses the three documents in the repository's worked handbook. Every added draft preamble and approval record exists only in a temporary test directory. No human approval or edit is inferred from these examples.

## Reproduction

From the Tali project root with Python 3.12 or newer, run the following commands.

```sh
python tools/check_fidelity.py --config examples/handbook/tali.fidelity.json
python -m unittest discover -s tests -p '*redline*.py' -v
```

The source documents, voice copies, skeletons, profile and audience came from revision `c05f651b27367e838682126dd1bddee2a5e82cab`. The test uses the checker in this change. See [the pilot controls](../tests/test_redline_pilot.py) and [the ordinary checker tests](../tests/test_check_redlines.py).

| Control | Observed result |
| --- | --- |
| Handbook fidelity | 35 of 35 mechanical items present across all three copies, with 14 setup, 11 overview and 10 data handling items |
| Same planted edit | Three rotations each held one document out. All three recognized the same edit from the two remaining independent sources. |
| Excluded classifications | All 21 negative controls withheld the rule. Each rotation tested a factual fix, qualifier, client convention, one-off, fidelity break, mixed edit and decline. |
| Misclassified repair | Restoring a missing sandbox limitation was identified as a fidelity change despite a style label. |
| Version and time | Missing version, active-row timestamps or comparison cutoff stopped pilot verification. A changed voice version could not inherit the approval. |
| Historical replay | A later decline did not affect the earlier result. A withdrawal blocked the rule immediately, including at the earlier cutoff. |
| Authority and privacy | Every new control checked the round's files byte for byte across success and failure. The checker returned no draft excerpts or document paths in these tests. |

## Decision boundary

The rotations test detection of a known change. They do not measure how often editors make this change or whether showing examples saves edits. A prior [voice differentiation review](voice-differentiation-2026-10-23.md) also documents why passing a fidelity check alone is insufficient.

For a real pilot, require an identical approved voice edit on at least two independent source hashes, exclude held-out sources from the count, and compare repeat edits at unchanged factual fidelity. Record ties and unknowns and keep the current voice and activation unchanged on inconclusive evidence. No profile promotion, automatic reuse or audience variants are part of this evaluation.
