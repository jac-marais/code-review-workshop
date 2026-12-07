#!/usr/bin/env python3
"""Deterministic lint for review draft comments, posting plans, and approval text."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


AUTO_SIGNATURE = re.compile(r"^> Auto review by \S.*$")
ANY_SIGNATURE = re.compile(r"^>\s*(?:auto review by|sent (?:by|with))\b", re.IGNORECASE)
SEVERITY_PREFIX = re.compile(r"^\s*(?:\*\*\s*)?(?:\[P[0-3]\]|P[0-3]\b[:\s*])")
NON_BLOCKING = re.compile(r"\bnon[-\s]?blocking\b", re.IGNORECASE)
BEFORE_MERGE = re.compile(r"\bbefore\s+merge\b", re.IGNORECASE)
STANDALONE_BLOCKING = re.compile(r"(?<![A-Za-z0-9-])(?<!non )blocking\b", re.IGNORECASE)
LIST_OR_BLOCK_PREFIX = re.compile(r"^\s*(?:[-*+]|\d+[.)]|>|#|\|)")


def has_mid_sentence_hard_wrap(text: str) -> bool:
    """Detect prose paragraphs hard-wrapped mid-sentence outside fenced or indented code blocks."""
    fence_char: str | None = None
    prev_prose: str | None = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if fence_char is None and (stripped.startswith("```") or stripped.startswith("~~~")):
            fence_char = stripped[:3]
            prev_prose = None
            continue
        if fence_char is not None:
            if stripped.startswith(fence_char):
                fence_char = None
            prev_prose = None
            continue
        if not stripped:
            prev_prose = None
            continue
        if raw_line.startswith(("    ", "\t")) or LIST_OR_BLOCK_PREFIX.match(raw_line):
            prev_prose = None
            continue
        if prev_prose is not None:
            if not prev_prose.endswith((".", "!", "?", ":", ";")) and stripped[0].islower():
                return True
        prev_prose = stripped
    return False


def lint_comment(
    comment: dict[str, Any], prefix: str, *, require_voice: bool = False
) -> list[str]:
    errors: list[str] = []
    body = comment.get("body")
    if not isinstance(body, str) or not body.strip():
        return [f"{prefix}.body must be a non-empty string"]

    if "—" in body or "–" in body:
        errors.append(f"{prefix}.body contains an em or en dash")
    if has_mid_sentence_hard_wrap(body):
        errors.append(f"{prefix}.body contains a mid-sentence hard line wrap")

    lines = [line.strip() for line in body.splitlines() if line.strip()]
    last_line = lines[-1] if lines else ""
    voice = comment.get("voice")
    if require_voice and voice is None:
        errors.append(f"{prefix} is missing required 'voice' ('auto' or 'personal')")
    elif voice == "auto":
        if not AUTO_SIGNATURE.match(last_line):
            errors.append(
                f"{prefix} has voice 'auto' but does not end with '> Auto review by <model>'"
            )
    elif voice == "personal":
        if any(ANY_SIGNATURE.match(line) for line in lines):
            errors.append(f"{prefix} has voice 'personal' but includes a bot signature line")
        if SEVERITY_PREFIX.match(lines[0]):
            errors.append(f"{prefix} has voice 'personal' but starts with a severity prefix")
    elif voice is not None:
        errors.append(f"{prefix}.voice is invalid: {voice}")

    return errors


def lint_wrapper_text(text: str, label: str) -> list[str]:
    errors: list[str] = []
    if "—" in text or "–" in text:
        errors.append(f"{label} contains an em or en dash")
    if has_mid_sentence_hard_wrap(text):
        errors.append(f"{label} contains a mid-sentence hard line wrap")
    if NON_BLOCKING.search(text):
        if BEFORE_MERGE.search(text):
            errors.append(f"{label} pairs 'non-blocking' with 'before merge'")
        without_non_blocking = NON_BLOCKING.sub("", text)
        if STANDALONE_BLOCKING.search(without_non_blocking):
            errors.append(f"{label} pairs 'non-blocking' with 'blocking'")
    return errors


def lint_approval_body(text: str, label: str = "approval_body") -> list[str]:
    errors: list[str] = []
    if "—" in text or "–" in text:
        errors.append(f"{label} contains an em or en dash")
    non_empty = [line.strip() for line in text.splitlines() if line.strip()]
    if len(non_empty) > 1:
        errors.append(f"{label} must be empty or at most one line")
    if any(ANY_SIGNATURE.match(line) for line in non_empty):
        errors.append(f"{label} must not contain a signature footer")
    return errors


def lint_result_and_plan(
    result: dict[str, Any],
    posting_plan: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    comments = result.get("output_comments")
    if not isinstance(comments, list):
        return ["output_comments must be an array"]

    result_by_id: dict[str, dict[str, Any]] = {}
    for index, comment in enumerate(comments):
        if not isinstance(comment, dict):
            errors.append(f"output_comments[{index}] must be an object")
            continue
        issue_id = comment.get("issue_id")
        if isinstance(issue_id, str) and issue_id.strip():
            result_by_id[issue_id] = comment
        errors.extend(
            lint_comment(
                comment,
                f"output_comments[{index}]",
                require_voice=(posting_plan is not None),
            )
        )

    if posting_plan is not None:
        if not isinstance(posting_plan, dict):
            errors.append("posting plan must be an object")
            return errors
        plan_comments = posting_plan.get("comments")
        if plan_comments is not None:
            if not isinstance(plan_comments, list):
                errors.append("posting_plan.comments must be an array")
            else:
                declared = posting_plan.get("declared_count")
                if (
                    not isinstance(declared, int)
                    or isinstance(declared, bool)
                    or declared < 0
                ):
                    errors.append(
                        "posting_plan.declared_count is required and must be a non-negative integer"
                    )
                elif declared != len(plan_comments):
                    errors.append(
                        f"posting_plan.declared_count ({declared}) does not match comments length ({len(plan_comments)})"
                    )
                seen_plan_ids: set[str] = set()
                for idx, item in enumerate(plan_comments):
                    if not isinstance(item, dict):
                        errors.append(f"posting_plan.comments[{idx}] must be an object")
                        continue
                    item_id = item.get("issue_id")
                    if not isinstance(item_id, str) or not item_id.strip():
                        errors.append(f"posting_plan.comments[{idx}].issue_id must be a non-empty string")
                        continue
                    if item_id in seen_plan_ids:
                        errors.append(
                            f"posting_plan.comments[{idx}].issue_id is duplicated: {item_id}"
                        )
                        continue
                    seen_plan_ids.add(item_id)
                    if item_id not in result_by_id:
                        errors.append(
                            f"posting_plan.comments[{idx}].issue_id ({item_id}) not found in review-result.json"
                        )
                        continue
                    merged = {**result_by_id[item_id], **item}
                    errors.extend(
                        lint_comment(
                            merged,
                            f"posting_plan.comments[{idx}]",
                            require_voice=True,
                        )
                    )

        review_body = posting_plan.get("review_body")
        if isinstance(review_body, str) and review_body.strip():
            errors.extend(lint_wrapper_text(review_body, "posting_plan.review_body"))

        approval_body = posting_plan.get("approval_body")
        if isinstance(approval_body, str) and approval_body.strip():
            errors.extend(lint_approval_body(approval_body, "posting_plan.approval_body"))

    return errors


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="Path to review-result.json")
    parser.add_argument(
        "--posting-plan",
        type=Path,
        default=None,
        help="Optional posting-plan.json to verify wrapper, approval text, and count integrity.",
    )
    args = parser.parse_args(argv)
    try:
        result = load_json(args.result)
        plan = load_json(args.posting_plan) if args.posting_plan else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not isinstance(result, dict):
        print("review result must be a JSON object", file=sys.stderr)
        return 1
    errors = lint_result_and_plan(result, plan)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("draft comments passed lint")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
