#!/usr/bin/env python3
"""Check whether an approved style choice recurs in independent full copies.

Read-only. Reports rule IDs for human review. Never emits document text or
changes a voice spec. See docs/redline-check.md for the intake format.
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import check_fidelity as fidelity


CLASSES = {"voice-rule change", "fact correction", "qualifier", "fidelity break",
           "one-off phrasing", "client convention", "mixed", "declined"}
STATES = {"approved", "pending", "withdrawn", "declined", "contradicted"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON field.")
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def local(root, name):
    require(isinstance(name, str) and name and not Path(name).is_absolute(), "Expected a relative path.")
    path = (root / name).resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file(), "Files must be local to this round.")
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signature(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value),
            "Use short opaque IDs for redlines, voices and rules.")
    return value


def validate_pins(pins):
    require(isinstance(pins, dict) and set(pins) == {"scope", "pairs", "subjects"}
            and isinstance(pins["pairs"], dict) and isinstance(pins["subjects"], dict)
            and pins["pairs"].keys() <= pins["subjects"].keys(), "Invalid pin file.")
    for value in (pins["scope"], *pins["subjects"].values(), *pins["pairs"].values()):
        require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "Invalid pin.")


def edit_signature(before, after):
    """Compare the entire changed span. Different edits can share a rule ID."""
    left, right = before.split(), after.split()
    start = 0
    while start < min(len(left), len(right)) and left[start] == right[start]:
        start += 1
    while len(left) > start and len(right) > start and left[-1] == right[-1]:
        left.pop()
        right.pop()
    return signature([left[start:], right[start:]])


def protected(source, draft, approved, cfg, doc, skeleton):
    declared = fidelity.declared_for(cfg, doc)
    items = fidelity.extract_items(source, cfg, declared, skeleton)
    # A repair to a missing qualifier is a fidelity edit, even when the
    # final copy now passes the normal check. No waiver transfers here.
    for text in (source, draft, approved):
        match = fidelity.matchable(text)
        if not all(fidelity.present(kind, item, *match) for kind, item in items):
            return False
    # Check additions as well as omissions. Keep automatic checks enabled
    # here even if the ordinary fidelity configuration relaxes one of them.
    def automatic(text):
        return Counter(fidelity.extract_items(text, {}, []))

    return automatic(draft) == automatic(approved) == automatic(source)


def _parse_utc(value, label):
    from datetime import datetime, timezone
    require(isinstance(value, str) and value.strip(), f"Invalid {label}.")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, f"{label} requires a timezone.")
    return dt.astimezone(timezone.utc)


def inspect(manifest, *, pins=None, holdout=None, as_of=None, pilot=False):
    require((pins is None) == (holdout is None), "Expected both pins and a held-out source.")
    cutoff_dt = _parse_utc(as_of, "as_of") if as_of is not None else None
    if pins is not None:
        validate_pins(pins)
    root = manifest.resolve().parent
    data = read(manifest)
    allowed_round_keys = {"voice", "profile", "audience", "coverage", "rows", "voice_version"}
    required_round_keys = {"voice", "profile", "audience", "coverage", "rows"}
    require(required_round_keys <= set(data) <= allowed_round_keys, "Unexpected round fields.")
    require(data["coverage"] == "full", "Only full-coverage rounds are supported.")
    voice = identifier(data["voice"])
    voice_version = identifier(data["voice_version"]) if "voice_version" in data else ""
    if pilot:
        require(voice_version, "Pilot rounds require a voice version.")
        require(pins is None or cutoff_dt is not None, "Pilot comparisons require an as-of cutoff.")
    config = local(root, "tali.fidelity.json")
    read(config)  # also reject duplicate fields in the existing fidelity config
    cfg = fidelity.load_config(str(config))
    spec = cfg["voices"][voice]
    require(not cfg.get("sources_ref") and not spec["ref"], "Use a local full-coverage checkout.")
    require(cfg.get("skeletons_dir"), "A fact skeleton is required.")
    rows = data["rows"]
    require(isinstance(rows, list) and rows, "No redlines provided.")

    def current_scope():
        paths = [config, local(root, data["profile"]), local(root, data["audience"])]
        require(len(set(paths)) == 3 and all(p.read_bytes().strip() for p in paths),
                "Separate, nonempty config, voice profile and audience contract required.")
        scope_parts = [str(root), voice, [(str(p), digest(p.read_bytes())) for p in paths]]
        if voice_version:
            scope_parts.append(voice_version)
        return signature(scope_parts)

    scope = current_scope()

    def source_file(doc):
        require(isinstance(doc, str) and doc.endswith(".md") and "\\" not in doc
                and ".." not in Path(doc).parts and Path(doc).as_posix() == doc,
                "Expected a canonical document path.")
        require(not cfg.get("documents") or doc in cfg["documents"], "Document outside coverage.")
        return local(root, str(Path(cfg["sources_root"]) / doc))

    def identity(path):
        return digest(fidelity.squash(fidelity.read(str(path))).encode())

    # Shared phrases may only apply to a subset of documents. A phrase
    # declared for a specific document must still occur in that source.
    for doc, phrases in cfg.get("fidelity", {}).get("documents", {}).items():
        text = fidelity.matchable(fidelity.read(str(source_file(doc))))
        require(isinstance(phrases, list) and all(
            isinstance(p, str) and p.strip() and fidelity.contains(*text, fidelity.squash(p))
            for p in phrases), "Check document-specific fidelity declarations.")

    if pins is not None:
        held = identity(source_file(holdout))
    pairs, checks = {}, {}
    blocked, disallowed = set(), set()
    withdrawals = {}
    seen, sources = {}, {}
    subjects = {}
    eligible = defaultdict(set)
    required_row_keys = {"id", "rule", "document", "draft", "approval", "class", "status"}
    optional_row_keys = {"effective_at", "recorded_at"}
    for row in rows:
        require(required_row_keys <= set(row) <= (required_row_keys | optional_row_keys),
                "Unexpected redline fields.")
        rid, rule = identifier(row["id"]), identifier(row["rule"])
        if rid in seen:
            require(seen[rid] == row, "Conflicting redline ID.")
            continue
        seen[rid] = row
        doc = row["document"]
        source = source_file(doc)
        source_id = sources[rid] = identity(source)
        subjects[rid] = signature([rule, doc])
        require(row["class"] in CLASSES and row["status"] in STATES, "Unrecognized class or status.")
        # Only withdrawal crosses the historical cutoff unconditionally.
        eff_dt = _parse_utc(row["effective_at"], "effective_at") if "effective_at" in row else None
        rec_dt = _parse_utc(row["recorded_at"], "recorded_at") if "recorded_at" in row else None
        if row["status"] == "withdrawn":
            withdrawals[rid] = signature([scope, subjects[rid], row])
        elif pilot:
            require(eff_dt is not None and rec_dt is not None, "Pilot rows require both timestamps.")
        if cutoff_dt is not None and row["status"] != "withdrawn":
            require(eff_dt is not None and rec_dt is not None, "Bi-temporal cutoff requires effective_at and recorded_at.")
            if eff_dt > cutoff_dt or rec_dt > cutoff_dt:
                checks[rid] = "after cutoff"
                continue
        if row["status"] in {"withdrawn", "contradicted", "declined"} or row["class"] == "declined":
            blocked.add(rule)
        if row["class"] != "voice-rule change" or row["status"] != "approved":
            disallowed.add(source_id)
            checks[rid] = "excluded"
            continue
        draft = local(root, row["draft"])
        approved = local(root, str(Path(spec["dir"]) / doc))
        approval = local(root, row["approval"])
        skeleton = local(root, str(Path(cfg["skeletons_dir"]) / (doc[:-3] + ".skeleton.md")))
        files = (source, draft, approved, approval, skeleton)
        require(len(set(files)) == len(files), "Expected separate source, drafts, approval and skeleton.")
        hashes = [digest(path.read_bytes()) for path in files]
        require(all(p.read_bytes().strip() for p in files), "Empty evidence file.")
        source_text, before, after = (fidelity.read(str(p)) for p in files[:3])
        require(source_id == digest(fidelity.squash(source_text).encode()), "Source changed during check.")
        items = fidelity.parse_skeleton(str(skeleton))
        pair = signature([scope, row, hashes])
        pairs[rid] = pair
        if pins is not None and (scope != pins["scope"] or pins["pairs"].get(rid) != pair):
            checks[rid] = "changed revision"
            blocked.add(rule)
            disallowed.add(source_id)
        elif not items:
            checks[rid] = "no mechanical anchors"
            disallowed.add(source_id)
        elif not protected(source_text, before, after, cfg, doc, items):
            checks[rid] = "fidelity change"
            disallowed.add(source_id)
        elif fidelity.squash(before) == fidelity.squash(after):
            checks[rid] = "unchanged"
        elif pins is not None and source_id == held:
            checks[rid] = "held out"
        else:
            checks[rid] = "matched"
            eligible[rule].add((source_id, edit_signature(before, after)))
        require(hashes == [digest(path.read_bytes()) for path in files], "Evidence changed during check.")

    require(scope == current_scope() and data == read(manifest), "Round changed during check.")
    if pins is None:
        return {"scope": scope, "pairs": pairs, "subjects": subjects}
    require(pins["subjects"] == subjects, "Changed intake. Retain withdrawn rows and check revisions.")
    for row in rows:
        if checks[row["id"]] == "matched" and sources[row["id"]] in disallowed:
            checks[row["id"]] = "mixed document"
    counts = {}
    inconsistent = set()
    for rule in sorted({row["rule"] for row in rows}):
        edits = {(key, edit) for key, edit in eligible[rule] if key not in disallowed}
        if len({edit for _, edit in edits}) > 1:
            inconsistent.add(rule)
        counts[rule] = len({source_id for source_id, _ in edits})
    result = {
        "checks": checks,
        "independent_sources": counts,
        "inconsistent_edits": sorted(inconsistent),
        "review_only": [
            rule for rule, count in counts.items()
            if rule not in blocked | inconsistent and count >= 2
        ],
        "withdrawal_lineage": {
            "scope": scope,
            "withdrawn_ids": sorted(withdrawals),
            "blocked_rules": sorted(blocked),
            "withdrawal_revisions": withdrawals,
        },
    }
    if pilot:
        # Mechanical recurrence is a review question, never a promotion verdict.
        result["pilot"] = {
            "unique_redlines": len(checks),
            "check_counts": dict(Counter(checks.values())),
            "recurring_rules": len(result["review_only"]),
            "scope_matches": scope == pins["scope"],
        }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Local intake next to tali.fidelity.json")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", action="store_true", help="Print revision pins for the reviewed intake")
    mode.add_argument("--pins", type=Path, help="Previously captured JSON pins")
    parser.add_argument("--holdout", help="Source document being considered, excluded from recurrence")
    parser.add_argument("--as-of", dest="as_of", default=None, help="Optional bi-temporal UTC cutoff timestamp")
    parser.add_argument("--pilot", action="store_true",
                        help="Require a versioned round, timestamps and a cutoff for comparison")
    args = parser.parse_args(argv)
    if bool(args.pins) != bool(args.holdout):
        parser.error("Use --pins and --holdout together.")
    try:
        result = inspect(
            args.manifest,
            pins=read(args.pins) if args.pins else None,
            holdout=args.holdout,
            as_of=args.as_of,
            pilot=args.pilot,
        )
    except (OSError, LookupError, TypeError, AttributeError, ValueError, fidelity.ConfigError) as error:
        # Keep private source phrases and filenames out of error reports.
        message = str(error) if type(error) is ValueError else "Check local files, IDs and fidelity config."
        print(message, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
