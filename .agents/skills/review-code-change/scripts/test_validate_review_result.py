#!/usr/bin/env python3
"""Tests for review-result validation."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from validate_review_result import WORKBENCHES, main, validate, validate_ledger


REPO_ROOT = Path(__file__).resolve().parents[4]


def valid_check(**overrides: object) -> dict:
    check = {
        "name": "unit-tests",
        "required": True,
        "status": "passed",
        "scope": "src/source.ts unit tests",
        "revision": "abc1234",
        "evidence": "CI run 1001 passed on abc1234",
    }
    check.update(overrides)
    return check


def valid_result() -> dict:
    receipts = [
        {"kind": "workbench", "name": name, "state": "complete"}
        for name in sorted(WORKBENCHES)
    ]
    receipts.append({"kind": "changed_file", "name": "source.ts", "state": "complete"})
    return {
        "review_status": "complete",
        "delivery_state": "draft",
        "external_posting_authorized": False,
        "output_comments": [
            {
                "issue_id": "cache-tenant-boundary",
                "priority": "P1",
                "path": "source.ts",
                "side": "RIGHT",
                "line": 2,
                "body": "[P1] Include the tenant in this cache key.",
            }
        ],
        "suppressions": [],
        "cleared": [],
        "checks": [valid_check()],
        "blocking_limits": [],
        "completion_receipts": receipts,
    }


SNAPSHOT = {
    "base_commits_since_merge_base": 0,
    "changed_files": [
        {
            "path": "source.ts",
            "old_path": None,
            "left_ranges": [[2, 2]],
            "right_ranges": [[2, 3]],
        }
    ],
}


class ValidateReviewResultTests(unittest.TestCase):
    def test_schema_copies_stay_identical(self) -> None:
        root_schema = json.loads(
            (REPO_ROOT / "schemas" / "review-result.schema.json").read_text(encoding="utf-8")
        )
        skill_schema = json.loads(
            (
                REPO_ROOT
                / ".agents"
                / "skills"
                / "review-code-change"
                / "references"
                / "review-result.schema.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(root_schema, skill_schema)

    def test_accepts_valid_voice_and_rejects_invalid_voice(self) -> None:
        result = valid_result()
        result["output_comments"][0]["voice"] = "auto"
        self.assertEqual(validate(result, SNAPSHOT), [])
        result["output_comments"][0]["voice"] = "personal"
        self.assertEqual(validate(result, SNAPSHOT), [])
        for bad_voice in ("bot", ["auto"], {"voice": "auto"}):
            result["output_comments"][0]["voice"] = bad_voice
            self.assertTrue(any(".voice is invalid" in item for item in validate(result, SNAPSHOT)))

    def test_requires_code_sanitation_workbench_receipt(self) -> None:
        result = valid_result()
        result["completion_receipts"] = [
            r for r in result["completion_receipts"] if r["name"] != "code-sanitation"
        ]
        errors = validate(result, SNAPSHOT)
        self.assertTrue(any("missing mandatory workbenches: code-sanitation" in item for item in errors))

    def test_accepts_complete_draft(self) -> None:
        self.assertEqual(validate(valid_result(), SNAPSHOT), [])

    def test_rejects_incomplete_receipt_in_complete_result(self) -> None:
        result = valid_result()
        result["completion_receipts"][0] = {
            **result["completion_receipts"][0],
            "state": "incomplete",
            "limit": "truncated",
        }
        self.assertTrue(validate(result, SNAPSHOT))

    def test_rejects_complete_when_required_check_is_blocked_or_not_run(self) -> None:
        for bad_status in ("blocked", "not_run", "partial"):
            result = valid_result()
            result["checks"] = [
                valid_check(status=bad_status, limit="Docker unavailable on host")
            ]
            errors = validate(result, SNAPSHOT)
            self.assertTrue(
                any("review_status cannot be complete" in item for item in errors),
                f"expected complete rejection for status={bad_status}, got {errors}",
            )

    def test_accepts_blocked_optional_check_with_limit(self) -> None:
        result = valid_result()
        result["checks"] = [
            valid_check(),
            valid_check(
                name="local-e2e",
                required=False,
                status="blocked",
                limit="Docker unavailable locally; unit tests covered on CI",
            ),
        ]
        self.assertEqual(validate(result, SNAPSHOT), [])

    def test_rejects_non_passed_check_without_limit(self) -> None:
        result = valid_result()
        result["review_status"] = "incomplete"
        result["blocking_limits"] = ["sandbox blocked"]
        result["checks"] = [valid_check(status="blocked")]
        errors = validate(result, SNAPSHOT)
        self.assertTrue(any("requires a non-empty limit" in item for item in errors))

    def test_rejects_drifted_check_status_spelling_and_non_string_types(self) -> None:
        result = valid_result()
        result["checks"] = [valid_check(status="SUCCESS")]
        errors = validate(result, SNAPSHOT)
        self.assertTrue(any("status is invalid: SUCCESS" in item for item in errors))

        for bad_check in (
            valid_check(status=["passed"]),
            valid_check(kind=None),
            valid_check(kind={}),
            valid_check(limit=""),
            valid_check(evidence=""),
        ):
            bad_res = valid_result()
            bad_res["checks"] = [bad_check]
            self.assertTrue(validate(bad_res, SNAPSHOT), f"expected error for {bad_check}")

    def test_requires_current_base_integration_check_when_base_advanced(self) -> None:
        advanced_snapshot = {**SNAPSHOT, "base_commits_since_merge_base": 5}
        result = valid_result()
        errors = validate(result, advanced_snapshot)
        self.assertTrue(any("current_base_integration" in item for item in errors))

        result["checks"].append(
            valid_check(
                name="current-base-integration",
                kind="current_base_integration",
                required=False,
                status="not_run",
                limit="Reviewed against merge base only; not merged with current origin/main",
            )
        )
        self.assertEqual(validate(result, advanced_snapshot), [])

    def test_requires_unsettled_and_failed_snapshot_ci_checks_to_be_recorded_explicitly(self) -> None:
        unsettled_snapshot = {
            **SNAPSHOT,
            "status_checks": {
                "available": True,
                "total": 3,
                "passed": 1,
                "failed": 1,
                "pending": 0,
                "cancelled": 1,
                "unsettled_names": ["nightly-benchmarks"],
                "failed_names": ["typecheck"],
            },
        }
        result = valid_result()
        errors = validate(result, unsettled_snapshot)
        self.assertTrue(any("unsettled CI check 'nightly-benchmarks'" in item for item in errors))
        self.assertTrue(any("failed CI check 'typecheck'" in item for item in errors))

        # Recording both explicitly clears the omission errors.
        result_recorded = valid_result()
        result_recorded["checks"].extend(
            [
                valid_check(
                    name="nightly-benchmarks",
                    required=False,
                    status="partial",
                    limit="Optional benchmark job cancelled before completion",
                ),
                valid_check(
                    name="typecheck",
                    required=True,
                    status="failed",
                    evidence="CI run 1002 failed on typecheck",
                ),
            ]
        )
        self.assertEqual(validate(result_recorded, unsettled_snapshot), [])

        # Recording an unsettled check as required + partial still blocks review_status: complete.
        result_required = valid_result()
        result_required["checks"].extend(
            [
                valid_check(
                    name="nightly-benchmarks",
                    required=True,
                    status="partial",
                    limit="Required benchmark job cancelled in CI",
                ),
                valid_check(name="typecheck", required=True, status="failed"),
            ]
        )
        req_errors = validate(result_required, unsettled_snapshot)
        self.assertTrue(any("review_status cannot be complete" in item for item in req_errors))

    def test_rejects_post_without_authority(self) -> None:
        result = valid_result()
        result["delivery_state"] = "posted"
        self.assertIn(
            "posted delivery requires external posting authority",
            validate(result, SNAPSHOT),
        )

    def test_posting_result_requires_snapshot_with_platform_facts(self) -> None:
        message = "posting requires a snapshot captured with --platform-facts (pr_state and status_checks)"
        platform_snapshot = {**SNAPSHOT, "pr_state": "OPEN", "status_checks": {"available": False}}

        authorized_draft = valid_result()
        authorized_draft["external_posting_authorized"] = True

        posted = valid_result()
        posted["delivery_state"] = "posted"
        posted["external_posting_authorized"] = True

        for candidate in (authorized_draft, posted):
            self.assertIn(message, validate(candidate, None))
            self.assertIn(message, validate(candidate, SNAPSHOT))
            self.assertIn(message, validate(candidate, {**SNAPSHOT, "pr_state": "OPEN"}))
            self.assertEqual(validate(candidate, platform_snapshot), [])

        # Unauthorized draft reviews (including local working-tree reviews without a snapshot) stay valid.
        self.assertEqual(validate(valid_result(), SNAPSHOT), [])
        self.assertEqual(validate(valid_result(), None), [])

    def test_rejects_non_changed_anchor(self) -> None:
        result = valid_result()
        result["output_comments"][0]["line"] = 8
        self.assertTrue(any("not anchored" in item for item in validate(result, SNAPSHOT)))

    def test_accepts_anchored_existing_thread_suppression(self) -> None:
        result = valid_result()
        result["suppressions"] = [
            {
                "issue_id": "existing-zero-balance",
                "path": "source.ts",
                "side": "RIGHT",
                "line": 3,
                "existing_thread_id": "thread-1",
                "reason": "An unresolved thread already reports this issue.",
            }
        ]
        self.assertEqual(validate(result, SNAPSHOT), [])

    def test_accepts_cleared_entry(self) -> None:
        result = valid_result()
        result["cleared"] = [
            {
                "behavior": "Checkpoint ids order the newest-wins lookup as text.",
                "locator": "source.ts",
                "evidence": "The ids are UUIDv6, so text order is chronological.",
                "from_candidate": "ordering-guard-unsound",
            }
        ]
        self.assertEqual(validate(result, SNAPSHOT), [])

    def test_rejects_cleared_entry_without_evidence(self) -> None:
        result = valid_result()
        result["cleared"] = [{"behavior": "Something", "locator": "source.ts"}]
        self.assertTrue(
            any("cleared[0] is missing required fields" in item for item in validate(result, SNAPSHOT))
        )

    def test_rejects_duplicate_issue_across_comment_and_suppression(self) -> None:
        result = valid_result()
        result["suppressions"] = [
            {
                "issue_id": "cache-tenant-boundary",
                "path": "source.ts",
                "side": "RIGHT",
                "line": 3,
                "existing_thread_id": "thread-1",
                "reason": "An unresolved thread already reports this issue.",
            }
        ]
        self.assertTrue(any("duplicate issue_id" in item for item in validate(result, SNAPSHOT)))


def valid_ledger() -> list[dict]:
    return [
        {
            "candidate_id": "state-1",
            "workbench": "state-and-failure",
            "title": "Cache key omits the tenant",
            "disposition": "kept",
            "issue_id": "cache-tenant-boundary",
            "reason": "Reproduced a cross-tenant read.",
        },
        {
            "candidate_id": "security-1",
            "workbench": "security-and-privacy",
            "title": "Tenant missing from cache key",
            "disposition": "merged",
            "issue_id": "cache-tenant-boundary",
            "reason": "Same defect and fix as state-1.",
        },
        {
            "candidate_id": "design-1",
            "workbench": "design-and-maintainability",
            "title": "Helper name is vague",
            "disposition": "below_bar",
            "reason": "Style preference with no concrete consequence.",
        },
    ]


class ValidateCandidateLedgerTests(unittest.TestCase):
    def test_accepts_kept_merged_and_dropped_candidates(self) -> None:
        self.assertEqual(validate_ledger(valid_ledger(), valid_result()), [])

    def test_rejects_output_comment_without_ledger_candidate(self) -> None:
        ledger = [record for record in valid_ledger() if record["disposition"] == "below_bar"]
        self.assertTrue(
            any("no kept or merged ledger candidate" in item for item in validate_ledger(ledger, valid_result()))
        )

    def test_rejects_kept_candidate_naming_unknown_comment(self) -> None:
        ledger = valid_ledger()
        ledger[0]["issue_id"] = "missing-comment"
        self.assertTrue(
            any("does not name an output comment" in item for item in validate_ledger(ledger, valid_result()))
        )

    def test_rejects_unknown_disposition_and_duplicate_id(self) -> None:
        ledger = valid_ledger()
        ledger[2]["disposition"] = "ignored"
        ledger[1]["candidate_id"] = "state-1"
        errors = validate_ledger(ledger, valid_result())
        self.assertTrue(any("disposition is invalid" in item for item in errors))
        self.assertTrue(any("candidate_id is duplicated" in item for item in errors))

    def test_requires_existing_discussion_candidate_for_suppression(self) -> None:
        result = valid_result()
        result["suppressions"] = [
            {
                "issue_id": "existing-zero-balance",
                "path": "source.ts",
                "side": "RIGHT",
                "line": 3,
                "existing_thread_id": "thread-1",
                "reason": "An unresolved thread already reports this issue.",
            }
        ]
        self.assertTrue(
            any("no existing_discussion ledger candidate" in item for item in validate_ledger(valid_ledger(), result))
        )
        ledger = valid_ledger() + [
            {
                "candidate_id": "behavior-1",
                "workbench": "behavior-and-contracts",
                "title": "Zero balance renders as empty",
                "disposition": "existing_discussion",
                "issue_id": "existing-zero-balance",
                "reason": "Thread 1 already reports it.",
            }
        ]
        self.assertEqual(validate_ledger(ledger, result), [])

    def test_cleared_from_candidate_requires_disproved_ledger_entry(self) -> None:
        result = valid_result()
        result["cleared"] = [
            {
                "behavior": "Retry backoff stays bounded under transient errors.",
                "locator": "source.ts",
                "evidence": "Loop caps attempt count at 3 before rethrowing.",
                "from_candidate": "state-disproved",
            }
        ]
        ledger = valid_ledger() + [
            {
                "candidate_id": "state-disproved",
                "workbench": "state-and-failure",
                "title": "Retry loop appears unbounded",
                "disposition": "disproved",
                "reason": "Loop breaks after three attempts.",
            }
        ]
        self.assertEqual(validate_ledger(ledger, result), [])

        for bad_candidate, expected_disp in (
            ("design-1", "below_bar"),
            ("state-1", "kept"),
            ("security-1", "merged"),
        ):
            bad_result = valid_result()
            bad_result["cleared"] = [
                {
                    "behavior": "Checked behavior",
                    "locator": "source.ts",
                    "evidence": "Reviewed.",
                    "from_candidate": bad_candidate,
                }
            ]
            errors = validate_ledger(ledger, bad_result)
            self.assertTrue(
                any(f"got '{expected_disp}'" in item for item in errors),
                f"expected disposition error for {bad_candidate}, got {errors}",
            )

        unknown_result = valid_result()
        unknown_result["cleared"] = [
            {
                "behavior": "Checked behavior",
                "locator": "source.ts",
                "evidence": "Reviewed.",
                "from_candidate": "no-such-candidate",
            }
        ]
        self.assertTrue(
            any("does not name a ledger candidate" in item for item in validate_ledger(ledger, unknown_result))
        )


class ValidatorCommandLineTests(unittest.TestCase):
    def write_review(
        self,
        review_dir: Path,
        result: dict,
        snapshot: dict | None = None,
        ledger: list[dict] | None = None,
    ) -> Path:
        result_path = review_dir / "review-result.json"
        result_path.write_text(json.dumps(result), encoding="utf-8")
        if snapshot is not None:
            (review_dir / "review-snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
        if ledger is not None:
            (review_dir / "candidate-ledger.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in ledger), encoding="utf-8"
            )
        return result_path

    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exit_code = main(argv)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_bare_call_checks_sibling_snapshot_receipts(self) -> None:
        result = valid_result()
        result["completion_receipts"] = [
            r for r in result["completion_receipts"] if r["kind"] != "changed_file"
        ]
        with tempfile.TemporaryDirectory() as tmp:
            result_path = self.write_review(Path(tmp), result, snapshot=SNAPSHOT, ledger=valid_ledger())
            exit_code, _, stderr = self.run_main([str(result_path)])
        self.assertEqual(exit_code, 1)
        self.assertIn("missing changed-file receipts: source.ts", stderr)

    def test_bare_call_checks_sibling_ledger(self) -> None:
        ledger = [record for record in valid_ledger() if record["disposition"] == "below_bar"]
        with tempfile.TemporaryDirectory() as tmp:
            result_path = self.write_review(Path(tmp), valid_result(), snapshot=SNAPSHOT, ledger=ledger)
            exit_code, _, stderr = self.run_main([str(result_path)])
        self.assertEqual(exit_code, 1)
        self.assertIn("no kept or merged ledger candidate", stderr)

    def test_explicit_paths_override_siblings(self) -> None:
        broken_ledger = [{"candidate_id": "x"}]
        with tempfile.TemporaryDirectory() as tmp:
            review_dir = Path(tmp)
            result_path = self.write_review(review_dir, valid_result(), snapshot={}, ledger=broken_ledger)
            good_snapshot = review_dir / "frozen-snapshot.json"
            good_snapshot.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
            good_ledger = review_dir / "final-ledger.jsonl"
            good_ledger.write_text(
                "".join(json.dumps(record) + "\n" for record in valid_ledger()), encoding="utf-8"
            )
            exit_code, stdout, stderr = self.run_main(
                [str(result_path), "--snapshot", str(good_snapshot), "--ledger", str(good_ledger)]
            )
        self.assertEqual((exit_code, stderr), (0, ""))
        self.assertEqual(stdout, "review result is valid\n")

    def test_reports_skipped_checks_when_no_siblings_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result_path = self.write_review(Path(tmp), valid_result())
            exit_code, stdout, _ = self.run_main([str(result_path)])
        self.assertEqual(exit_code, 0)
        self.assertIn("no snapshot: changed-file receipt and anchor checks skipped", stdout)
        self.assertIn("no candidate ledger: ledger checks skipped", stdout)

    def test_corrupt_sibling_file_names_its_path_on_stderr(self) -> None:
        for broken_name in ("candidate-ledger.jsonl", "review-snapshot.json"):
            with tempfile.TemporaryDirectory() as tmp:
                review_dir = Path(tmp)
                result_path = self.write_review(
                    review_dir, valid_result(), snapshot=SNAPSHOT, ledger=valid_ledger()
                )
                broken_path = review_dir / broken_name
                broken_path.write_text("{not valid json\n", encoding="utf-8")
                exit_code, _, stderr = self.run_main([str(result_path)])
            self.assertEqual(exit_code, 1)
            self.assertIn(str(broken_path), stderr)


if __name__ == "__main__":
    unittest.main()
