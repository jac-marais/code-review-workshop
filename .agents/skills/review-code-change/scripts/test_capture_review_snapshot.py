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

    def test_counts_base_commits_since_merge_base(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            run(repo, "checkout", "main")
            (repo / "other.ts").write_text("export const other = 1;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "base advance 1")
            (repo / "other.ts").write_text("export const other = 2;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "base advance 2")
            new_base_oid = run(repo, "rev-parse", "HEAD")

            snapshot = build_snapshot(repo, new_base_oid, head_oid, False)
            self.assertEqual(snapshot["merge_base"], base_oid)
            self.assertEqual(snapshot["base_tip_oid"], new_base_oid)
            self.assertEqual(snapshot["base_commits_since_merge_base"], 2)

    def test_platform_facts_rejects_stale_head_and_stale_local_base(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            run(repo, "checkout", "main")
            (repo / "other.ts").write_text("export const other = 1;\n", encoding="utf-8")
            run(repo, "add", "other.ts")
            run(repo, "commit", "-m", "live base")
            live_base_oid = run(repo, "rev-parse", "HEAD")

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

    def test_platform_facts_rejects_merged_unless_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            facts = {
                "number": 42,
                "state": "MERGED",
                "headRefOid": head_oid,
                "baseRefOid": base_oid,
                "baseRefName": "main",
                "mergeCommit": {"oid": head_oid},
            }
            with self.assertRaises(SnapshotError) as merged_err:
                build_snapshot(repo, base_oid, head_oid, False, platform_facts=facts)
            self.assertIn("--allow-merged", str(merged_err.exception))

            allowed = build_snapshot(
                repo, base_oid, head_oid, False, platform_facts=facts, allow_merged=True
            )
            self.assertEqual(allowed["pr_state"], "MERGED")
            self.assertEqual(allowed["merge_commit"], head_oid)

    def test_compare_detects_moved_head_and_dirty_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, base_oid, head_oid = make_repo(directory)
            earlier = build_snapshot(repo, base_oid, head_oid, False)
            self.assertEqual(compare_snapshots(earlier, earlier), [])

            (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")
            dirty_snap = build_snapshot(repo, base_oid, head_oid, False)
            self.assertTrue(dirty_snap["user_checkout_dirty"])
            drifts = compare_snapshots(earlier, dirty_snap)
            self.assertTrue(any("user_checkout_status changed" in d for d in drifts))

            (repo / "untracked.txt").unlink()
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


if __name__ == "__main__":
    unittest.main()
