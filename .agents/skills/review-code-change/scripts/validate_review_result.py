#!/usr/bin/env python3
"""Validate a review result, its changed-line snapshot, and its candidate ledger when present."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


REQUIRED_KEYS = {
    "review_status",
    "delivery_state",
    "external_posting_authorized",
    "output_comments",
    "suppressions",
    "cleared",
    "checks",
    "blocking_limits",
    "completion_receipts",
}
WORKBENCHES = {
    "behavior-and-contracts",
    "state-and-failure",
    "security-and-privacy",
    "design-and-maintainability",
    "evidence-and-integration",
    "code-sanitation",
}
DISPOSITIONS = {
    "kept",
    "merged",
    "existing_discussion",
    "disproved",
    "not_introduced",
    "below_bar",
}
DISPOSITIONS_WITH_ISSUE = {"kept", "merged", "existing_discussion"}
CHECK_STATUSES = {"passed", "failed", "blocked", "not_run", "partial"}
INCOMPLETE_CHECK_STATUSES = {"blocked", "not_run", "partial"}
CHECK_KINDS = {"validation", "current_base_integration"}


def is_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def in_ranges(line: int, ranges: list[list[int]]) -> bool:
    return any(start <= line <= end for start, end in ranges)


def validate(data: Any, snapshot: Any | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["result must be an object"]
    missing = REQUIRED_KEYS - data.keys()
    extra = data.keys() - REQUIRED_KEYS
    if missing:
        errors.append(f"missing keys: {', '.join(sorted(missing))}")
    if extra:
        errors.append(f"unexpected keys: {', '.join(sorted(extra))}")
    if missing:
        return errors

    review_status = data["review_status"]
    if review_status not in {"complete", "incomplete"}:
        errors.append("review_status must be complete or incomplete")
    delivery_state = data["delivery_state"]
    if delivery_state not in {"draft", "posted"}:
        errors.append("delivery_state must be draft or posted")
    if not isinstance(data["external_posting_authorized"], bool):
        errors.append("external_posting_authorized must be boolean")
    if delivery_state == "posted" and data["external_posting_authorized"] is not True:
        errors.append("posted delivery requires external posting authority")

    for key in ("output_comments", "suppressions", "cleared", "checks", "blocking_limits", "completion_receipts"):
        if not isinstance(data[key], list):
            errors.append(f"{key} must be an array")
    if errors:
        return errors

    if review_status == "complete" and data["blocking_limits"]:
        errors.append("complete result cannot have blocking limits")
    if review_status == "incomplete" and not data["blocking_limits"]:
        errors.append("incomplete result requires at least one blocking limit")
    if any(not is_string(item) for item in data["blocking_limits"]):
        errors.append("every blocking limit must be a non-empty string")

    has_current_base_integration_check = False
    recorded_check_names: set[str] = set()
    for index, check in enumerate(data["checks"]):
        prefix = f"checks[{index}]"
        if not isinstance(check, dict):
            errors.append(f"{prefix} must be an object")
            continue
        required_fields = {"name", "required", "status", "scope", "revision"}
        allowed_fields = required_fields | {"kind", "limit", "evidence"}
        if required_fields - check.keys():
            errors.append(f"{prefix} is missing required fields")
            continue
        if set(check) - allowed_fields:
            errors.append(f"{prefix} has unexpected fields")
        for key in ("name", "scope", "revision"):
            if not is_string(check[key]):
                errors.append(f"{prefix}.{key} must be a non-empty string")
        if is_string(check.get("name")):
            recorded_check_names.add(check["name"].strip())
        if not isinstance(check["required"], bool):
            errors.append(f"{prefix}.required must be boolean")
        status = check["status"]
        if not isinstance(status, str) or status not in CHECK_STATUSES:
            errors.append(f"{prefix}.status is invalid: {status}")
            status = None
        if "kind" in check:
            kind = check["kind"]
            if not isinstance(kind, str) or kind not in CHECK_KINDS:
                errors.append(f"{prefix}.kind is invalid: {kind}")
            elif kind == "current_base_integration":
                has_current_base_integration_check = True
        limit = check.get("limit")
        if limit is not None and not is_string(limit):
            errors.append(f"{prefix}.limit must be a non-empty string or null")
        evidence = check.get("evidence")
        if evidence is not None and not is_string(evidence):
            errors.append(f"{prefix}.evidence must be a non-empty string or null")
        if status in INCOMPLETE_CHECK_STATUSES and not is_string(limit):
            errors.append(f"{prefix} requires a non-empty limit when status is {status}")
        if (
            review_status == "complete"
            and check.get("required") is True
            and status in INCOMPLETE_CHECK_STATUSES
        ):
            errors.append(
                f"{prefix} is required and {status}, so review_status cannot be complete"
            )

    receipt_names: set[tuple[str, str]] = set()
    workbench_names: set[str] = set()
    file_names: set[str] = set()
    for index, receipt in enumerate(data["completion_receipts"]):
        prefix = f"completion_receipts[{index}]"
        if not isinstance(receipt, dict):
            errors.append(f"{prefix} must be an object")
            continue
        if set(receipt) - {"kind", "name", "state", "limit"}:
            errors.append(f"{prefix} has unexpected keys")
        kind, name, state = receipt.get("kind"), receipt.get("name"), receipt.get("state")
        if kind not in {"changed_file", "workbench"}:
            errors.append(f"{prefix}.kind is invalid")
        if not is_string(name):
            errors.append(f"{prefix}.name must be a non-empty string")
            continue
        if state not in {"complete", "incomplete"}:
            errors.append(f"{prefix}.state is invalid")
        if state == "incomplete" and not is_string(receipt.get("limit")):
            errors.append(f"{prefix} needs a limit when incomplete")
        if review_status == "complete" and state != "complete":
            errors.append(f"{prefix} must be complete for a complete result")
        identity = (kind, name)
        if identity in receipt_names:
            errors.append(f"duplicate completion receipt: {kind} {name}")
        receipt_names.add(identity)
        if kind == "workbench":
            workbench_names.add(name)
        elif kind == "changed_file":
            file_names.add(name)

    missing_workbenches = WORKBENCHES - workbench_names
    if missing_workbenches:
        errors.append(f"missing mandatory workbenches: {', '.join(sorted(missing_workbenches))}")

    requires_platform_facts = (
        delivery_state == "posted" or data["external_posting_authorized"] is True
    )
    changed_files: dict[str, dict[str, Any]] = {}
    if snapshot is None:
        if requires_platform_facts:
            errors.append(
                "posting requires a snapshot captured with --platform-facts (pr_state and status_checks)"
            )
    else:
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("changed_files"), list):
            errors.append("snapshot must contain a changed_files array")
        else:
            changed_files = {item["path"]: item for item in snapshot["changed_files"]}
            missing_files = changed_files.keys() - file_names
            extra_files = file_names - changed_files.keys()
            if missing_files:
                errors.append(f"missing changed-file receipts: {', '.join(sorted(missing_files))}")
            if extra_files:
                errors.append(f"unknown changed-file receipts: {', '.join(sorted(extra_files))}")
            base_ahead = snapshot.get("base_commits_since_merge_base")
            if (
                isinstance(base_ahead, int)
                and not isinstance(base_ahead, bool)
                and base_ahead > 0
                and not has_current_base_integration_check
            ):
                errors.append(
                    "snapshot shows base advanced past merge base; record a check with kind 'current_base_integration'"
                )
            status_checks = snapshot.get("status_checks")
            if requires_platform_facts and not (
                is_string(snapshot.get("pr_state")) and isinstance(status_checks, dict)
            ):
                errors.append(
                    "posting requires a snapshot captured with --platform-facts (pr_state and status_checks)"
                )
            if isinstance(status_checks, dict) and status_checks.get("available") is True:
                for field, label in (
                    ("unsettled_names", "unsettled"),
                    ("failed_names", "failed"),
                ):
                    names = status_checks.get(field)
                    if not isinstance(names, list):
                        continue
                    for raw_name in names:
                        if is_string(raw_name) and raw_name.strip() not in recorded_check_names:
                            errors.append(
                                f"snapshot shows {label} CI check '{raw_name.strip()}'; "
                                "record it explicitly in checks (with status and limit if still incomplete)"
                            )

    issue_ids: set[str] = set()
    for index, comment in enumerate(data["output_comments"]):
        prefix = f"output_comments[{index}]"
        if not isinstance(comment, dict):
            errors.append(f"{prefix} must be an object")
            continue
        required = {"issue_id", "priority", "path", "side", "line", "body"}
        allowed = required | {"pull_request", "voice"}
        if required - comment.keys():
            errors.append(f"{prefix} is missing required fields")
            continue
        if set(comment) - allowed:
            errors.append(f"{prefix} has unexpected fields")
        if "voice" in comment and (
            not isinstance(comment["voice"], str)
            or comment["voice"] not in {"auto", "personal"}
        ):
            errors.append(f"{prefix}.voice is invalid")
        issue_id = comment["issue_id"]
        if not is_string(issue_id):
            errors.append(f"{prefix}.issue_id must be a non-empty string")
        elif issue_id in issue_ids:
            errors.append(f"duplicate output issue_id: {issue_id}")
        else:
            issue_ids.add(issue_id)
        if comment["priority"] not in {"P0", "P1", "P2", "P3"}:
            errors.append(f"{prefix}.priority is invalid")
        if not is_string(comment["path"]):
            errors.append(f"{prefix}.path must be a non-empty string")
        if comment["side"] not in {"LEFT", "RIGHT"}:
            errors.append(f"{prefix}.side is invalid")
        if not isinstance(comment["line"], int) or isinstance(comment["line"], bool) or comment["line"] < 1:
            errors.append(f"{prefix}.line must be a positive integer")
        if not is_string(comment["body"]):
            errors.append(f"{prefix}.body must be a non-empty string")
        if changed_files and comment.get("path") in changed_files and isinstance(comment.get("line"), int):
            ranges = changed_files[comment["path"]].get(
                "right_ranges" if comment.get("side") == "RIGHT" else "left_ranges", []
            )
            if not in_ranges(comment["line"], ranges):
                errors.append(f"{prefix} is not anchored to a changed {comment.get('side')} line")
        elif changed_files and comment.get("path") not in changed_files:
            errors.append(f"{prefix}.path is not in the changed-file snapshot")

    for index, entry in enumerate(data["cleared"]):
        prefix = f"cleared[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{prefix} must be an object")
            continue
        required = {"behavior", "locator", "evidence"}
        allowed = required | {"from_candidate"}
        if required - entry.keys():
            errors.append(f"{prefix} is missing required fields")
            continue
        if set(entry) - allowed:
            errors.append(f"{prefix} has unexpected fields")
        for key in sorted(required):
            if not is_string(entry[key]):
                errors.append(f"{prefix}.{key} must be a non-empty string")
        from_candidate = entry.get("from_candidate")
        if from_candidate is not None and not is_string(from_candidate):
            errors.append(f"{prefix}.from_candidate must be a non-empty string or null")

    for index, suppression in enumerate(data["suppressions"]):
        prefix = f"suppressions[{index}]"
        if not isinstance(suppression, dict):
            errors.append(f"{prefix} must be an object")
            continue
        required = {"issue_id", "path", "side", "line", "existing_thread_id", "reason"}
        allowed = required | {"pull_request"}
        if required - suppression.keys():
            errors.append(f"{prefix} is missing required fields")
            continue
        if set(suppression) - allowed:
            errors.append(f"{prefix} has unexpected fields")
        issue_id = suppression["issue_id"]
        if not is_string(issue_id):
            errors.append(f"{prefix}.issue_id must be a non-empty string")
        elif issue_id in issue_ids:
            errors.append(f"duplicate issue_id across comments and suppressions: {issue_id}")
        else:
            issue_ids.add(issue_id)
        for key in ("path", "existing_thread_id", "reason"):
            if not is_string(suppression[key]):
                errors.append(f"{prefix}.{key} must be a non-empty string")
        if suppression["side"] not in {"LEFT", "RIGHT"}:
            errors.append(f"{prefix}.side is invalid")
        if not isinstance(suppression["line"], int) or isinstance(suppression["line"], bool) or suppression["line"] < 1:
            errors.append(f"{prefix}.line must be a positive integer")
        if changed_files and suppression.get("path") in changed_files and isinstance(suppression.get("line"), int):
            ranges = changed_files[suppression["path"]].get(
                "right_ranges" if suppression.get("side") == "RIGHT" else "left_ranges", []
            )
            if not in_ranges(suppression["line"], ranges):
                errors.append(f"{prefix} is not anchored to a changed {suppression.get('side')} line")
        elif changed_files and suppression.get("path") not in changed_files:
            errors.append(f"{prefix}.path is not in the changed-file snapshot")

    return errors


def validate_ledger(records: list[Any], result: dict) -> list[str]:
    errors: list[str] = []
    comment_ids = {c.get("issue_id") for c in result.get("output_comments", []) if isinstance(c, dict)}
    suppression_ids = {s.get("issue_id") for s in result.get("suppressions", []) if isinstance(s, dict)}
    candidate_ids: set[str] = set()
    candidate_dispositions: dict[str, str] = {}
    kept_ids: set[str] = set()
    discussion_ids: set[str] = set()
    for index, record in enumerate(records):
        prefix = f"candidate_ledger[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{prefix} must be an object")
            continue
        for key in ("candidate_id", "workbench", "title", "reason"):
            if not is_string(record.get(key)):
                errors.append(f"{prefix}.{key} must be a non-empty string")
        candidate_id = record.get("candidate_id")
        if candidate_id in candidate_ids:
            errors.append(f"{prefix}.candidate_id is duplicated: {candidate_id}")
        candidate_ids.add(candidate_id)
        disposition = record.get("disposition")
        if disposition not in DISPOSITIONS:
            errors.append(f"{prefix}.disposition is invalid: {disposition}")
            continue
        if is_string(candidate_id):
            candidate_dispositions[candidate_id] = disposition
        issue_id = record.get("issue_id")
        if disposition not in DISPOSITIONS_WITH_ISSUE:
            continue
        if disposition == "existing_discussion":
            if issue_id not in suppression_ids:
                errors.append(f"{prefix}.issue_id does not name a suppression: {issue_id}")
            discussion_ids.add(issue_id)
        else:
            if issue_id not in comment_ids:
                errors.append(f"{prefix}.issue_id does not name an output comment: {issue_id}")
            kept_ids.add(issue_id)
    for issue_id in sorted(comment_ids - kept_ids, key=str):
        errors.append(f"output comment has no kept or merged ledger candidate: {issue_id}")
    for issue_id in sorted(suppression_ids - discussion_ids, key=str):
        errors.append(f"suppression has no existing_discussion ledger candidate: {issue_id}")
    for index, entry in enumerate(result.get("cleared", [])):
        if not isinstance(entry, dict):
            continue
        from_candidate = entry.get("from_candidate")
        if not is_string(from_candidate):
            continue
        if from_candidate not in candidate_dispositions:
            errors.append(
                f"cleared[{index}].from_candidate does not name a ledger candidate: {from_candidate}"
            )
        elif candidate_dispositions[from_candidate] != "disproved":
            errors.append(
                f"cleared[{index}].from_candidate must have disposition 'disproved', "
                f"got '{candidate_dispositions[from_candidate]}': {from_candidate}"
            )
    return errors


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[Any]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def explicit_or_sibling(explicit: Path | None, result_path: Path, sibling_name: str) -> Path | None:
    if explicit is not None:
        return explicit
    sibling = result_path.parent / sibling_name
    return sibling if sibling.is_file() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="changed-line snapshot; defaults to review-snapshot.json beside the result",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        help="candidate-ledger.jsonl for the same review; defaults to the one beside the result",
    )
    args = parser.parse_args(argv)
    snapshot_path = explicit_or_sibling(args.snapshot, args.result, "review-snapshot.json")
    ledger_path = explicit_or_sibling(args.ledger, args.result, "candidate-ledger.jsonl")
    current_path = args.result
    try:
        result = load(current_path)
        snapshot = None
        if snapshot_path:
            current_path = snapshot_path
            snapshot = load(current_path)
        ledger = None
        if ledger_path:
            current_path = ledger_path
            ledger = load_jsonl(current_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"{current_path}: {exc}", file=sys.stderr)
        return 1
    errors = validate(result, snapshot)
    if ledger is not None and isinstance(result, dict):
        errors.extend(validate_ledger(ledger, result))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("review result is valid")
    if snapshot_path is None:
        print("no snapshot: changed-file receipt and anchor checks skipped")
    if ledger_path is None:
        print("no candidate ledger: ledger checks skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
