#!/usr/bin/env python3
"""Capture read-only local Git facts for one review range."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class SnapshotError(RuntimeError):
    """Raised when exact review facts cannot be established."""


def git(repo: Path, *args: str) -> str:
    env = os.environ.copy()
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    command = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        f"core.hooksPath={os.devnull}",
        "-c",
        "core.quotePath=false",
        "-C",
        str(repo),
        *args,
    ]
    result = subprocess.run(
        command,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
        env=env,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise SnapshotError(f"git command failed ({result.returncode}): {detail}")
    return result.stdout


def resolve_commit(repo: Path, revision: str) -> str:
    return git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").strip()


def commit_exists(repo: Path, oid: str) -> bool:
    try:
        git(repo, "cat-file", "-e", f"{oid}^{{commit}}")
        return True
    except SnapshotError:
        return False


def is_ancestor(repo: Path, ancestor_oid: str, descendant_oid: str) -> bool:
    env = os.environ.copy()
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "-c",
            f"core.hooksPath={os.devnull}",
            "-C",
            str(repo),
            "merge-base",
            "--is-ancestor",
            ancestor_oid,
            descendant_oid,
        ],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    return result.returncode == 0


def parse_name_status(raw: str) -> list[dict[str, Any]]:
    fields = raw.split("\0")
    if fields and not fields[-1]:
        fields.pop()
    files: list[dict[str, Any]] = []
    index = 0
    while index < len(fields):
        status = fields[index]
        index += 1
        if status.startswith(("R", "C")):
            if index + 1 >= len(fields):
                raise SnapshotError("truncated rename or copy record")
            old_path, path = fields[index], fields[index + 1]
            index += 2
            files.append({"status": status, "path": path, "old_path": old_path})
        else:
            if index >= len(fields):
                raise SnapshotError("truncated changed-file record")
            files.append({"status": status, "path": fields[index], "old_path": None})
            index += 1
    return files


def diff_path(value: str, prefix: str) -> str | None:
    value = value.strip()
    if value == "/dev/null":
        return None
    if value.startswith(prefix):
        return value[len(prefix) :]
    return value


def parse_line_ranges(diff: str) -> dict[str, dict[str, list[list[int]]]]:
    ranges: dict[str, dict[str, list[list[int]]]] = {}
    old_path: str | None = None
    new_path: str | None = None
    for line in diff.splitlines():
        if line.startswith("--- "):
            old_path = diff_path(line[4:], "a/")
            continue
        if line.startswith("+++ "):
            new_path = diff_path(line[4:], "b/")
            continue
        match = HUNK.match(line)
        if not match:
            continue
        old_start = int(match.group(1))
        old_count = int(match.group(2) or "1")
        new_start = int(match.group(3))
        new_count = int(match.group(4) or "1")
        if old_path and old_count:
            item = ranges.setdefault(old_path, {"LEFT": [], "RIGHT": []})
            item["LEFT"].append([old_start, old_start + old_count - 1])
        if new_path and new_count:
            item = ranges.setdefault(new_path, {"LEFT": [], "RIGHT": []})
            item["RIGHT"].append([new_start, new_start + new_count - 1])
    return ranges


def summarize_status_checks(raw_rollup: Any) -> dict[str, Any]:
    """Normalize GitHub CheckRun and StatusContext entries into compact check counts."""
    if raw_rollup is None:
        return {"available": False}
    if not isinstance(raw_rollup, list):
        raise SnapshotError("platform statusCheckRollup must be a list when present")

    passed = 0
    failed = 0
    pending = 0
    cancelled = 0
    unsettled_names: list[str] = []
    seen_unsettled: set[str] = set()
    failed_names: list[str] = []
    seen_failed: set[str] = set()

    def note_unsettled(name: str) -> None:
        if name not in seen_unsettled:
            seen_unsettled.add(name)
            unsettled_names.append(name)

    def note_failed(name: str) -> None:
        if name not in seen_failed:
            seen_failed.add(name)
            failed_names.append(name)

    for index, item in enumerate(raw_rollup):
        if not isinstance(item, dict):
            raise SnapshotError(f"platform statusCheckRollup[{index}] must be an object")
        name = (
            str(item.get("name") or item.get("context") or f"check-{index + 1}").strip()
            or f"check-{index + 1}"
        )
        raw_status = item.get("status")
        raw_conclusion = item.get("conclusion")
        raw_state = item.get("state")

        if isinstance(raw_status, str) and raw_status.strip():
            status = raw_status.strip().upper()
            conclusion = (
                raw_conclusion.strip().upper()
                if isinstance(raw_conclusion, str) and raw_conclusion.strip()
                else ""
            )
            if status == "COMPLETED":
                if conclusion in {"SUCCESS", "NEUTRAL", "SKIPPED"}:
                    passed += 1
                elif conclusion == "CANCELLED":
                    cancelled += 1
                    note_unsettled(name)
                elif conclusion in {
                    "FAILURE",
                    "TIMED_OUT",
                    "ACTION_REQUIRED",
                    "STARTUP_FAILURE",
                    "STALE",
                }:
                    failed += 1
                    note_failed(name)
                else:
                    pending += 1
                    note_unsettled(name)
            else:
                pending += 1
                note_unsettled(name)
        elif isinstance(raw_state, str) and raw_state.strip():
            state = raw_state.strip().upper()
            if state == "SUCCESS":
                passed += 1
            elif state in {"FAILURE", "ERROR"}:
                failed += 1
                note_failed(name)
            else:
                pending += 1
                note_unsettled(name)
        else:
            pending += 1
            note_unsettled(name)

    return {
        "available": True,
        "total": len(raw_rollup),
        "passed": passed,
        "failed": failed,
        "pending": pending,
        "cancelled": cancelled,
        "unsettled_names": unsettled_names,
        "failed_names": failed_names,
    }


def extract_platform_fields(platform_facts: dict[str, Any]) -> dict[str, Any]:
    """Normalize required PR fields from gh pr view or GitHub REST/GraphQL JSON."""
    if not isinstance(platform_facts, dict):
        raise SnapshotError("platform facts must be a JSON object")

    head_oid = platform_facts.get("headRefOid")
    if not head_oid and isinstance(platform_facts.get("head"), dict):
        head_oid = platform_facts["head"].get("sha")

    base_oid = platform_facts.get("baseRefOid")
    if not base_oid and isinstance(platform_facts.get("base"), dict):
        base_oid = platform_facts["base"].get("sha")

    base_ref_name = platform_facts.get("baseRefName")
    if not base_ref_name and isinstance(platform_facts.get("base"), dict):
        base_ref_name = platform_facts["base"].get("ref")

    raw_state = platform_facts.get("state")
    pr_state = str(raw_state).upper() if isinstance(raw_state, str) and raw_state.strip() else None
    if platform_facts.get("merged") is True and pr_state != "MERGED":
        pr_state = "MERGED"

    merge_commit = platform_facts.get("mergeCommit")
    if isinstance(merge_commit, dict):
        merge_commit = merge_commit.get("oid")
    if not merge_commit:
        merge_commit = platform_facts.get("merge_commit_sha")

    raw_title = platform_facts.get("title")
    pr_title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else None

    raw_body = platform_facts.get("body")
    body_present = "body" in platform_facts and (raw_body is None or isinstance(raw_body, str))
    body_text = (raw_body or "") if body_present else None
    body_length = len(body_text) if body_text is not None else None

    status_checks = summarize_status_checks(platform_facts.get("statusCheckRollup"))

    missing = []
    if not isinstance(head_oid, str) or not head_oid.strip():
        missing.append("headRefOid")
    if not isinstance(base_oid, str) or not base_oid.strip():
        missing.append("baseRefOid")
    if not pr_state:
        missing.append("state")
    if missing:
        raise SnapshotError(
            f"platform facts missing required field(s): {', '.join(missing)}"
        )

    return {
        "number": platform_facts.get("number"),
        "pr_state": pr_state,
        "head_ref_oid": head_oid.strip(),
        "base_ref_oid": base_oid.strip(),
        "base_ref_name": base_ref_name,
        "merge_commit": merge_commit.strip() if isinstance(merge_commit, str) and merge_commit.strip() else None,
        "is_draft": platform_facts.get("isDraft"),
        "pr_title": pr_title,
        "pr_body_present": body_present,
        "pr_body_text": body_text,
        "pr_body_length": body_length,
        "status_checks": status_checks,
    }


def validate_platform_facts(
    root: Path,
    base: str,
    base_oid: str,
    head_oid: str,
    platform_facts: dict[str, Any],
    *,
    allow_merged: bool,
) -> dict[str, Any]:
    facts = extract_platform_fields(platform_facts)

    if facts["pr_state"] == "MERGED" and not allow_merged:
        raise SnapshotError(
            "pull request is already MERGED; re-run with --allow-merged to review as a post-merge follow-up"
        )

    platform_head = facts["head_ref_oid"]
    if head_oid != platform_head:
        raise SnapshotError(
            f"stale local head: resolved {head_oid} does not match platform headRefOid {platform_head}; "
            "fetch the PR head into a disposable snapshot clone under review-work/"
        )

    platform_base = facts["base_ref_oid"]
    if not commit_exists(root, platform_base):
        raise SnapshotError(
            f"platform baseRefOid {platform_base} is missing from this checkout; "
            "fetch the live remote base into a disposable snapshot clone under review-work/"
        )
    # GitHub's baseRefOid can lag the live base branch tip after the PR's last sync,
    # so require that resolved --base includes (is a descendant of or equals) baseRefOid.
    if not is_ancestor(root, platform_base, base_oid):
        base_hint = facts["base_ref_name"] or "base"
        raise SnapshotError(
            f"stale local base: resolved --base {base} ({base_oid}) does not include platform baseRefOid "
            f"{platform_base}; fetch origin/{base_hint} into a disposable snapshot clone under review-work/"
        )

    return facts


def normalized_checkout_status(entries: list[str] | None) -> list[str]:
    """Drop volatile ahead/behind header lines so fetching origin/<base> does not look like checkout edits."""
    if not entries:
        return []
    return [entry for entry in entries if not entry.startswith("# branch.ab ")]


def compare_snapshots(earlier: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Return human-readable drift messages when head, base, state, or checkout moved."""
    drifts: list[str] = []
    if earlier.get("head_oid") != current.get("head_oid"):
        drifts.append(
            f"head_oid moved: {earlier.get('head_oid')} -> {current.get('head_oid')}"
        )
    earlier_base = earlier.get("base_tip_oid") or earlier.get("base_oid")
    current_base = current.get("base_tip_oid") or current.get("base_oid")
    if earlier_base != current_base:
        drifts.append(f"base_tip_oid moved: {earlier_base} -> {current_base}")
    if earlier.get("merge_base") != current.get("merge_base"):
        drifts.append(
            f"merge_base moved: {earlier.get('merge_base')} -> {current.get('merge_base')}"
        )
    if earlier.get("pr_state") != current.get("pr_state"):
        drifts.append(
            f"pr_state changed: {earlier.get('pr_state')} -> {current.get('pr_state')}"
        )
    if normalized_checkout_status(earlier.get("user_checkout_status")) != normalized_checkout_status(
        current.get("user_checkout_status")
    ):
        drifts.append("user_checkout_status changed since earlier snapshot")
    return drifts


def build_snapshot(
    repo: Path,
    base: str,
    head: str | None,
    working_tree: bool,
    *,
    platform_facts: dict[str, Any] | None = None,
    allow_merged: bool = False,
    user_checkout: Path | None = None,
    pr_body_output: Path | None = None,
) -> dict[str, Any]:
    root = Path(git(repo, "rev-parse", "--show-toplevel").strip()).resolve()
    base_oid = resolve_commit(root, base)
    head_oid = resolve_commit(root, head or "HEAD")

    normalized_platform: dict[str, Any] | None = None
    if platform_facts is not None:
        normalized_platform = validate_platform_facts(
            root, base, base_oid, head_oid, platform_facts, allow_merged=allow_merged
        )

    merge_bases = [
        value for value in git(root, "merge-base", "--all", base_oid, head_oid).splitlines() if value
    ]
    if len(merge_bases) != 1:
        raise SnapshotError(f"expected one best merge base, found {len(merge_bases)}")
    merge_base = merge_bases[0]
    base_commits_since_merge_base = int(
        git(root, "rev-list", "--count", f"{merge_base}..{base_oid}").strip()
    )

    if working_tree:
        diff_endpoints = [merge_base]
    else:
        diff_endpoints = [merge_base, head_oid]

    name_status = git(
        root,
        "diff",
        "--no-ext-diff",
        "--name-status",
        "-z",
        "-M",
        "-C",
        *diff_endpoints,
        "--",
    )
    changed_files = parse_name_status(name_status)
    diff = git(
        root,
        "diff",
        "--no-ext-diff",
        "--no-color",
        "--unified=0",
        *diff_endpoints,
        "--",
    )
    line_ranges = parse_line_ranges(diff)

    if working_tree:
        tracked_paths = {item["path"] for item in changed_files}
        for entry in git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0"):
            if entry.startswith("?? "):
                path = entry[3:]
                if path not in tracked_paths:
                    changed_files.append({"status": "?", "path": path, "old_path": None})

    for item in changed_files:
        current = line_ranges.get(item["path"], {"LEFT": [], "RIGHT": []})
        old = line_ranges.get(item.get("old_path") or item["path"], current)
        item["right_ranges"] = current["RIGHT"]
        item["left_ranges"] = old["LEFT"]

    status_target = (
        Path(git(user_checkout, "rev-parse", "--show-toplevel").strip()).resolve()
        if user_checkout is not None
        else root
    )
    status = [
        entry
        for entry in git(status_target, "status", "--porcelain=v2", "-z", "--branch").split("\0")
        if entry
    ]
    user_checkout_dirty = any(not entry.startswith("# ") for entry in status)

    snapshot: dict[str, Any] = {
        "schema_version": 1,
        "mode": "working_tree" if working_tree else "committed_range",
        "repository_root": str(root),
        "user_checkout_root": str(status_target),
        "base_oid": base_oid,
        "base_tip_oid": base_oid,
        "head_oid": head_oid,
        "merge_bases": merge_bases,
        "merge_base": merge_base,
        "base_commits_since_merge_base": base_commits_since_merge_base,
        "changed_files": changed_files,
        "user_checkout_dirty": user_checkout_dirty,
        "user_checkout_status": status,
    }
    if normalized_platform is not None:
        snapshot["pr_state"] = normalized_platform["pr_state"]
        snapshot["pr_number"] = normalized_platform["number"]
        snapshot["base_ref_name"] = normalized_platform["base_ref_name"]
        snapshot["platform_base_ref_oid"] = normalized_platform["base_ref_oid"]
        snapshot["merge_commit"] = normalized_platform["merge_commit"]
        snapshot["pr_title"] = normalized_platform["pr_title"]
        snapshot["pr_body_present"] = normalized_platform["pr_body_present"]
        snapshot["pr_body_length"] = normalized_platform["pr_body_length"]
        snapshot["status_checks"] = normalized_platform["status_checks"]
        if pr_body_output is not None:
            if not normalized_platform["pr_body_present"]:
                raise SnapshotError(
                    "platform facts did not include a string 'body' field for --pr-body-output; "
                    "pass 'body' in gh pr view --json"
                )
            pr_body_output.parent.mkdir(parents=True, exist_ok=True)
            pr_body_output.write_text(normalized_platform["pr_body_text"] or "", encoding="utf-8")
            snapshot["pr_body_path"] = str(pr_body_output.resolve())
    elif pr_body_output is not None:
        raise SnapshotError("--pr-body-output requires --platform-facts")
    return snapshot


def load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"could not read {label} ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise SnapshotError(f"{label} must be a JSON object ({path})")
    return data


def non_empty_path(value: str) -> Path:
    if not value.strip():
        raise argparse.ArgumentTypeError("must be a non-empty path when provided")
    return Path(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head")
    parser.add_argument("--working-tree", action="store_true")
    parser.add_argument(
        "--user-checkout",
        type=non_empty_path,
        default=None,
        help="Optional user checkout path to monitor separately when --repo is a disposable snapshot clone.",
    )
    parser.add_argument(
        "--platform-facts",
        type=Path,
        help="Path to live platform PR JSON (e.g. from gh pr view --json ...).",
    )
    parser.add_argument(
        "--allow-merged",
        action="store_true",
        help="Allow capturing a snapshot for an already-merged PR (for post-merge follow-ups).",
    )
    parser.add_argument(
        "--compare",
        type=Path,
        help="Path to an earlier snapshot JSON; fail if head, base, PR state, or checkout status changed.",
    )
    parser.add_argument(
        "--pr-body-output",
        type=non_empty_path,
        default=None,
        help="Optional local path to write the raw PR body text from --platform-facts as untrusted review data.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    if args.working_tree and args.head:
        parser.error("--head and --working-tree are mutually exclusive")
    if not args.working_tree and not args.head:
        parser.error("--head is required for a committed range")

    try:
        platform_facts = (
            load_json(args.platform_facts, "platform facts")
            if args.platform_facts
            else None
        )
        snapshot = build_snapshot(
            args.repo,
            args.base,
            args.head,
            args.working_tree,
            platform_facts=platform_facts,
            allow_merged=args.allow_merged,
            user_checkout=args.user_checkout,
            pr_body_output=args.pr_body_output,
        )
        if args.compare:
            earlier = load_json(args.compare, "earlier snapshot")
            drifts = compare_snapshots(earlier, snapshot)
            if drifts:
                for line in drifts:
                    print(line, file=sys.stderr)
                return 1
    except SnapshotError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    rendered = json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
