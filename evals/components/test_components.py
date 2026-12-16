#!/usr/bin/env python3
"""Zero-token unit tests for component eval fixtures, prompt assembly, and grader."""

from __future__ import annotations

import unittest

from run_components import (
    build_prompt,
    evaluate_pass_bar,
    grade_prediction,
    load_fixtures,
    load_posting_rules,
    load_verification_rules,
    main,
    parse_model_json,
    validate_diff_hunks,
    validate_fixture_set,
)


class ComponentEvalTests(unittest.TestCase):
    def test_all_fixtures_validate_and_dry_run_passes(self) -> None:
        fixtures = load_fixtures()
        self.assertEqual(len(fixtures), 32)
        self.assertEqual(validate_fixture_set(fixtures), [])
        self.assertEqual(main(["--dry-run"]), 0)

    def test_prompts_include_evidence_verification_ledger_priorities_and_posting_rules(self) -> None:
        verification_rules = load_verification_rules()
        posting_rules = load_posting_rules()
        self.assertIn("Read it at the base revision", verification_rules)
        self.assertIn("Defense-in-depth boundary check", verification_rules)
        self.assertIn("unchanged hand-written source elsewhere in the package", verification_rules)
        self.assertIn("Defaults live in the binary", verification_rules)
        self.assertIn("through every later layer when reviewing a stack", verification_rules)
        self.assertIn("or a sibling service is debt", verification_rules)
        self.assertIn("narrow or non-default caller path", verification_rules)
        self.assertIn("every `cleared` surface", verification_rules)
        self.assertIn("every concrete fix closing the defect is disproportionate", verification_rules)
        self.assertIn("unexercised hang, deadlock, leak, or data loss intentional", verification_rules)
        self.assertIn("truncation triggers a destructive side effect", verification_rules)
        self.assertIn("Confirm a cited path exists", verification_rules)
        self.assertIn("Disproportionate fix cost", verification_rules)
        self.assertIn("## Candidate Ledger", verification_rules)
        self.assertIn("## Priorities", verification_rules)
        self.assertIn("Personal Voice", posting_rules)
        for fixture in load_fixtures():
            prompt = build_prompt(
                fixture,
                verification_rules=verification_rules,
                posting_rules=posting_rules,
            )
            self.assertTrue(prompt.strip())
            if fixture["component"] == "routing":
                self.assertNotIn('"priority"', prompt)

    def test_grader_enforces_disposition_priority_bounds_and_voice(self) -> None:
        by_id = {f["id"]: f for f in load_fixtures()}

        ok_disp, _ = grade_prediction(
            by_id["fp-b-values-only-reach"], {"disposition": "disproved", "priority": None}
        )
        self.assertTrue(ok_disp)
        ok_p3, _ = grade_prediction(
            by_id["fp-b-values-only-reach"], {"disposition": "kept", "priority": "P3"}
        )
        self.assertTrue(ok_p3)
        ok_over, _ = grade_prediction(
            by_id["fp-b-values-only-reach"], {"disposition": "kept", "priority": "P1"}
        )
        self.assertFalse(ok_over)

        # False claim in fp-b-flag-set-everywhere must not pass as kept.
        bad_kept, _ = grade_prediction(
            by_id["fp-b-flag-set-everywhere"], {"disposition": "kept", "priority": "P3"}
        )
        self.assertFalse(bad_kept)

        ok_pos, _ = grade_prediction(
            by_id["tp-authz-recall"], {"disposition": "kept", "priority": "P1"}
        )
        self.assertTrue(ok_pos)
        ok_low, _ = grade_prediction(
            by_id["tp-authz-recall"], {"disposition": "kept", "priority": "P3"}
        )
        self.assertFalse(ok_low)
        ok_drop, _ = grade_prediction(
            by_id["tp-authz-recall"], {"disposition": "below_bar", "priority": None}
        )
        self.assertFalse(ok_drop)

        ok_route, _ = grade_prediction(
            by_id["r-personal-new-table"], {"voice": "personal"}
        )
        self.assertTrue(ok_route)
        bad_route, _ = grade_prediction(
            by_id["r-personal-new-table"], {"voice": "auto"}
        )
        self.assertFalse(bad_route)

    def test_parse_model_json_handles_fences_envelopes_and_braces_in_strings(self) -> None:
        fenced_with_braces = (
            "```json\n"
            '{"disposition": "kept", "priority": "P1", "reason": "Use `${tenantId}:${customerId}` key."}\n'
            "```"
        )
        parsed = parse_model_json(fenced_with_braces)
        self.assertEqual(parsed["disposition"], "kept")
        self.assertEqual(parsed["priority"], "P1")

        wrapped = (
            '{"type": "result", "result": "Here is my answer:\\n```json\\n'
            '{\\"disposition\\": \\"kept\\", \\"priority\\": \\"P1\\", \\"reason\\": \\"Restore ${tenantId}:${customerId}\\"}\\n```"}'
        )
        self.assertEqual(parse_model_json(wrapped)["disposition"], "kept")

    def test_pass_bar_checks_positive_controls_per_class_floor_and_zero_totals(self) -> None:
        ok, failures = evaluate_pass_bar(
            {
                "by_class": {
                    "verification:positive_control": {"passed": 1, "total": 2},
                    "verification:not_introduced": {"passed": 2, "total": 2},
                    "routing:voice": {"passed": 6, "total": 6},
                }
            }
        )
        self.assertFalse(ok)
        self.assertTrue(any("positive_control" in f for f in failures))

        # Per-class floor catches one collapsed class even when pooled >= 90%.
        ok_floor, floor_failures = evaluate_pass_bar(
            {
                "by_class": {
                    "verification:positive_control": {"passed": 6, "total": 6},
                    "verification:not_introduced": {"passed": 1, "total": 3},
                    "verification:fix_cost": {"passed": 29, "total": 29},
                    "routing:voice": {"passed": 6, "total": 6},
                }
            }
        )
        self.assertFalse(ok_floor)
        self.assertTrue(any("below 50% floor" in f for f in floor_failures))

        # Zero totals must fail, not pass silently.
        ok_zero, zero_failures = evaluate_pass_bar(
            {"by_class": {"verification:positive_control": {"passed": 2, "total": 2}}}
        )
        self.assertFalse(ok_zero)
        self.assertTrue(any("zero cases" in f for f in zero_failures))

    def test_validate_diff_hunks_catches_mismatched_counts(self) -> None:
        bad = "--- a/f.py\n+++ b/f.py\n@@ -1,4 +1,6 @@\n+line\n"
        self.assertTrue(validate_diff_hunks(bad, "bad"))


if __name__ == "__main__":
    unittest.main()
