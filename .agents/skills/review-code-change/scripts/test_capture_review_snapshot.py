#!/usr/bin/env python3
"""Tests for local Git snapshot capture and freshness guards."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from capture_review_snapshot import SnapshotError, build_snapshot, compare_snapshots, main


def run(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def make_repo(directory: str) -> tuple[Path, str, str]:
    repo = Path(directory)
    run(repo, "init", "-b", "main")
    run(repo, "config", "user.name", "Fixture")
    run(repo, "config", "user.email", "fixture@example.test")
    source = repo / "source.ts"
    source.write_text("export const value = 1;\n", encoding="utf-8")
    run(repo, "add", "source.ts")
    run(repo, "commit", "-m", "base")
    base_oid = run(repo, "rev-parse", "HEAD")

    run(repo, "checkout", "-b", "feature")
    source.write_text("export const value = 2;\n", encoding="utf-8")
    run(repo, "add", "source.ts")
    run(repo, "commit", "-m", "feature change")
    head_oid = run(repo, "rev-parse", "HEAD")
    return repo, base_oid, head_oid


class CaptureSnapshotTests(unittest.TestCase):
    def test_captures_exact_committed_range_and_changed_lines(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            snapshot = build_snapshot(repo, base_oid, head_oid, False)

            self.assertEqual(snapshot["mode"], "committed_range")
            self.assertEqual(len(snapshot["merge_bases"]), 1)
            self.assertEqual(snapshot["base_tip_oid"], base_oid)
            self.assertEqual(snapshot["base_commits_since_merge_base"], 0)
            self.assertFalse(snapshot["user_checkout_dirty"])
            self.assertEqual(snapshot["changed_files"][0]["path"], "source.ts")
            self.assertEqual(snapshot["changed_files"][0]["right_ranges"], [[1, 1]])

    def test_counts_base_commits_and_accepts_live_base_ahead_of_platform_base_ref_oid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            run(repo, "checkout", "main")
            (repo / "other.ts").write_text("export const other = 1;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "base advance 1")
            (repo / "other.ts").write_text("export const other = 2;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "base advance 2")
            live_base_oid = run(repo, "rev-parse", "HEAD")

            # GitHub baseRefOid still points to base_oid while live main advanced 2 commits.
            snapshot = build_snapshot(
                repo,
                live_base_oid,
                head_oid,
                False,
                platform_facts={
                    "number": 42,
                    "state": "OPEN",
                    "headRefOid": head_oid,
                    "baseRefOid": base_oid,
                    "baseRefName": "main",
                },
            )
            self.assertEqual(snapshot["merge_base"], base_oid)
            self.assertEqual(snapshot["base_tip_oid"], live_base_oid)
            self.assertEqual(snapshot["platform_base_ref_oid"], base_oid)
            self.assertEqual(snapshot["base_commits_since_merge_base"], 2)

    def test_platform_facts_rejects_missing_fields_stale_head_and_stale_local_base(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            run(repo, "checkout", "main")
            (repo / "other.ts").write_text("export const other = 1;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "live base")
            live_base_oid = run(repo, "rev-parse", "HEAD")

            with self.assertRaises(SnapshotError) as missing_fields:
                build_snapshot(repo, live_base_oid, head_oid, False, platform_facts={"number": 42})
            self.assertIn("missing required field", str(missing_fields.exception))

            with self.assertRaises(SnapshotError) as head_err:
                build_snapshot(
                    repo,
                    live_base_oid,
                    head_oid,
                    False,
                    platform_facts={
                        "number": 42,
                        "state": "OPEN",
                        "headRefOid": "0" * 40,
                        "baseRefOid": live_base_oid,
                        "baseRefName": "main",
                    },
                )
            self.assertIn("stale local head", str(head_err.exception))

            with self.assertRaises(SnapshotError) as base_err:
                build_snapshot(
                    repo,
                    base_oid,
                    head_oid,
                    False,
                    platform_facts={
                        "number": 42,
                        "state": "OPEN",
                        "headRefOid": head_oid,
                        "baseRefOid": live_base_oid,
                        "baseRefName": "main",
                    },
                )
            self.assertIn("stale local base", str(base_err.exception))

            with self.assertRaises(SnapshotError) as missing_base_err:
                build_snapshot(
                    repo,
                    live_base_oid,
                    head_oid,
                    False,
                    platform_facts={
                        "number": 42,
                        "state": "OPEN",
                        "headRefOid": head_oid,
                        "baseRefOid": "f" * 40,
                        "baseRefName": "main",
                    },
                )
            self.assertIn("missing from this checkout", str(missing_base_err.exception))

    def test_platform_facts_rejects_merged_unless_allowed_and_keeps_pr_head_oid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            run(repo, "checkout", "main")
            (repo / "teammate.ts").write_text("export const t = 1;\n", encoding="utf-8")
            run(repo, "add", "teammate.ts")
            run(repo, "commit", "-m", "teammate commit")
            run(repo, "merge", "--no-ff", "feature", "-m", "merge feature")
            merge_oid = run(repo, "rev-parse", "HEAD")
            self.assertNotEqual(merge_oid, head_oid)

            facts = {
                "number": 42,
                "state": "MERGED",
                "headRefOid": head_oid,
                "baseRefOid": base_oid,
                "baseRefName": "main",
                "mergeCommit": {"oid": merge_oid},
            }
            with self.assertRaises(SnapshotError) as merged_err:
                build_snapshot(repo, base_oid, head_oid, False, platform_facts=facts)
            self.assertIn("--allow-merged", str(merged_err.exception))

            # Even with --allow-merged, passing mergeCommit instead of headRefOid is rejected
            # because diffing against a merge commit pulls in unrelated base commits.
            with self.assertRaises(SnapshotError) as bad_head_err:
                build_snapshot(
                    repo, base_oid, merge_oid, False, platform_facts=facts, allow_merged=True
                )
            self.assertIn("stale local head", str(bad_head_err.exception))

            allowed = build_snapshot(
                repo, base_oid, head_oid, False, platform_facts=facts, allow_merged=True
            )
            self.assertEqual(allowed["pr_state"], "MERGED")
            self.assertEqual(allowed["merge_commit"], merge_oid)
            self.assertEqual([f["path"] for f in allowed["changed_files"]], ["source.ts"])

    def test_user_checkout_is_tracked_separately_and_branch_ab_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as snap_dir, tempfile.TemporaryDirectory() as user_dir:
            snap_repo, base_oid, head_oid = make_repo(snap_dir)
            user_repo, _, _ = make_repo(user_dir)
            earlier = build_snapshot(
                snap_repo, base_oid, head_oid, False, user_checkout=user_repo
            )
            # Volatile branch.ab header change alone should not trigger checkout drift.
            simulated = {
                **earlier,
                "user_checkout_status": ["# branch.ab +0 -3", *earlier["user_checkout_status"]],
            }
            self.assertEqual(compare_snapshots(earlier, simulated), [])

            # Real file edit in user_repo must trigger drift even when snap_repo is clean.
            (user_repo / "local-edit.txt").write_text("wip\n", encoding="utf-8")
            later = build_snapshot(
                snap_repo, base_oid, head_oid, False, user_checkout=user_repo
            )
            self.assertTrue(later["user_checkout_dirty"])
            drifts = compare_snapshots(earlier, later)
            self.assertTrue(any("user_checkout_status changed" in d for d in drifts))

    def test_empty_user_checkout_flag_exits_with_argparse_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            with self.assertRaises(SystemExit) as ctx:
                main(
                    [
                        "--repo",
                        str(repo),
                        "--base",
                        base_oid,
                        "--head",
                        head_oid,
                        "--user-checkout",
                        "",
                    ]
                )
            self.assertEqual(ctx.exception.code, 2)

    def test_compare_exits_nonzero_on_moved_head(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            earlier = build_snapshot(repo, base_oid, head_oid, False)
            (repo / "source.ts").write_text("export const value = 3;\n", encoding="utf-8")
            run(repo, "add", "source.ts")
            run(repo, "commit", "-m", "second feature commit")
            new_head_oid = run(repo, "rev-parse", "HEAD")

            earlier_path = Path(directory) / "earlier.json"
            earlier_path.write_text(json.dumps(earlier), encoding="utf-8")
            exit_code = main(
                [
                    "--repo",
                    str(repo),
                    "--base",
                    base_oid,
                    "--head",
                    new_head_oid,
                    "--compare",
                    str(earlier_path),
                ]
            )
            self.assertEqual(exit_code, 1)

    def test_captures_pr_title_body_and_status_check_rollup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            body_file = Path(directory) / "review" / "pr-body.md"
            snapshot = build_snapshot(
                repo,
                base_oid,
                head_oid,
                False,
                platform_facts={
                    "number": 55,
                    "state": "OPEN",
                    "headRefOid": head_oid,
                    "baseRefOid": base_oid,
                    "baseRefName": "main",
                    "title": "  Add batch archive flush  ",
                    "body": "## Summary\nFlushes archive batches.\n",
                    "statusCheckRollup": [
                        {"name": "unit-tests", "status": "COMPLETED", "conclusion": "SUCCESS"},
                        {"name": "lint", "status": "COMPLETED", "conclusion": "SKIPPED"},
                        {"name": "nightly-benchmarks", "status": "COMPLETED", "conclusion": "CANCELLED"},
                        {"name": "e2e-suite", "status": "IN_PROGRESS", "conclusion": ""},
                        {"name": "typecheck", "status": "COMPLETED", "conclusion": "FAILURE"},
                        {"context": "ci/deploy-preview", "state": "PENDING"},
                        {"context": "ci/cla", "state": "SUCCESS"},
                    ],
                },
                pr_body_output=body_file,
            )
            self.assertEqual(snapshot["pr_title"], "Add batch archive flush")
            self.assertTrue(snapshot["pr_body_present"])
            self.assertEqual(snapshot["pr_body_length"], len("## Summary\nFlushes archive batches.\n"))
            self.assertEqual(snapshot["pr_body_path"], str(body_file.resolve()))
            self.assertEqual(body_file.read_text(encoding="utf-8"), "## Summary\nFlushes archive batches.\n")
            self.assertEqual(
                snapshot["status_checks"],
                {
                    "available": True,
                    "total": 7,
                    "passed": 3,
                    "failed": 1,
                    "pending": 2,
                    "cancelled": 1,
                    "unsettled_names": ["nightly-benchmarks", "e2e-suite", "ci/deploy-preview"],
                    "failed_names": ["typecheck"],
                },
            )

    def test_distinguishes_absent_vs_empty_body_and_unavailable_vs_zero_checks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            absent = build_snapshot(
                repo,
                base_oid,
                head_oid,
                False,
                platform_facts={
                    "number": 56,
                    "state": "OPEN",
                    "headRefOid": head_oid,
                    "baseRefOid": base_oid,
                    "baseRefName": "main",
                },
            )
            self.assertFalse(absent["pr_body_present"])
            self.assertIsNone(absent["pr_body_length"])
            self.assertEqual(absent["status_checks"], {"available": False})

            with self.assertRaises(SnapshotError):
                build_snapshot(
                    repo,
                    base_oid,
                    head_oid,
                    False,
                    platform_facts={
                        "number": 56,
                        "state": "OPEN",
                        "headRefOid": head_oid,
                        "baseRefOid": base_oid,
                        "baseRefName": "main",
                    },
                    pr_body_output=Path(directory) / "missing-body.md",
                )

            for raw_body, out_name in (("", "empty-body.md"), (None, "null-body.md")):
                empty = build_snapshot(
                    repo,
                    base_oid,
                    head_oid,
                    False,
                    platform_facts={
                        "number": 57,
                        "state": "OPEN",
                        "headRefOid": head_oid,
                        "baseRefOid": base_oid,
                        "baseRefName": "main",
                        "body": raw_body,
                        "statusCheckRollup": [],
                    },
                    pr_body_output=Path(directory) / out_name,
                )
                self.assertTrue(empty["pr_body_present"])
                self.assertEqual(empty["pr_body_length"], 0)
                self.assertEqual((Path(directory) / out_name).read_text(encoding="utf-8"), "")
                self.assertEqual(
                    empty["status_checks"],
                    {
                        "available": True,
                        "total": 0,
                        "passed": 0,
                        "failed": 0,
                        "pending": 0,
                        "cancelled": 0,
                        "unsettled_names": [],
                        "failed_names": [],
                    },
                )


if __name__ == "__main__":
    unittest.main()
