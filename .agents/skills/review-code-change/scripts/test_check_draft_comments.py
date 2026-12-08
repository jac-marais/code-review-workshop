#!/usr/bin/env python3
"""Unit tests for deterministic review draft comment linting."""

from __future__ import annotations

import unittest

from check_draft_comments import (
    has_mid_sentence_hard_wrap,
    lint_approval_body,
    lint_comment,
    lint_result_and_plan,
    lint_wrapper_text,
)


class DraftCommentLintTests(unittest.TestCase):
    def test_accepts_valid_auto_and_personal_comments(self) -> None:
        result = {
            "output_comments": [
                {
                    "issue_id": "cache-key-tenant",
                    "voice": "auto",
                    "body": "**P1: Cache key omits tenant**\n\nTwo tenants share the same customer ID.\n\n> Auto review by Model X",
                },
                {
                    "issue_id": "new-table-question",
                    "voice": "personal",
                    "body": "Should we reuse the existing sessions table here instead of creating widget_sessions?",
                },
            ]
        }
        self.assertEqual(lint_result_and_plan(result), [])

    def test_rejects_auto_comment_with_wrong_or_missing_signature(self) -> None:
        bad_sig = lint_comment(
            {"voice": "auto", "body": "Bug description.\n\n> sent with Model X"},
            "output_comments[0]",
        )
        self.assertTrue(any("does not end with '> Auto review by <model>'" in e for e in bad_sig))

        missing_sig = lint_comment(
            {"voice": "auto", "body": "Bug description with no footer."},
            "output_comments[0]",
        )
        self.assertTrue(any("does not end with '> Auto review by <model>'" in e for e in missing_sig))

    def test_rejects_personal_comment_with_signature_or_severity_prefix(self) -> None:
        with_sig = lint_comment(
            {"voice": "personal", "body": "Should we keep one table?\n\n> Auto review by Model X"},
            "output_comments[0]",
        )
        self.assertTrue(any("bot signature" in e for e in with_sig))

        for bad_body in (
            "[P2] Should we keep one table?",
            "**[P1]** Should we keep one table?",
            "**P1:** Should we keep one table?",
        ):
            with_sev = lint_comment({"voice": "personal", "body": bad_body}, "output_comments[0]")
            self.assertTrue(any("severity prefix" in e for e in with_sev), f"missed {bad_body}")

    def test_rejects_dashes_and_mid_sentence_hard_wraps_but_ignores_code_blocks(self) -> None:
        dash_err = lint_comment(
            {"voice": "personal", "body": "Use the existing table — not a new one."},
            "output_comments[0]",
        )
        self.assertTrue(any("em or en dash" in e for e in dash_err))

        self.assertTrue(
            has_mid_sentence_hard_wrap("This sentence wraps\nmidway across two lines.")
        )
        self.assertFalse(
            has_mid_sentence_hard_wrap("```py\nlong_call(\n    arg_one,\n)\n```\n\nSingle line prose.")
        )
        self.assertFalse(
            has_mid_sentence_hard_wrap("~~~py\nfoo(a,\nb)\n~~~\n\nSingle line prose.")
        )
        self.assertFalse(
            has_mid_sentence_hard_wrap("See:\n\n    x = foo(a,\n    b)\n")
        )

    def test_rejects_wrapper_contradictions_and_bad_approval(self) -> None:
        before_merge = lint_wrapper_text(
            "Non-blocking auto-review findings. Two P1s worth addressing before merge.",
            "review_body",
        )
        self.assertTrue(any("pairs 'non-blocking' with 'before merge'" in e for e in before_merge))

        blocking_pair = lint_wrapper_text(
            "Non-blocking review, but one blocking issue.",
            "review_body",
        )
        self.assertTrue(any("pairs 'non-blocking' with 'blocking'" in e for e in blocking_pair))

        self.assertEqual(lint_wrapper_text("Non-blocking auto-review findings.", "review_body"), [])

        multi_line = lint_approval_body("LGTM!\nNice cleanup.")
        self.assertTrue(any("at most one line" in e for e in multi_line))

        signed_approval = lint_approval_body("> Auto review by Model X")
        self.assertTrue(any("signature footer" in e for e in signed_approval))

        self.assertEqual(lint_approval_body("LGTM"), [])
        self.assertEqual(lint_approval_body(""), [])

    def test_posting_plan_inherits_voice_requires_int_count_and_rejects_duplicates(self) -> None:
        result = {
            "output_comments": [
                {
                    "issue_id": "issue-a",
                    "voice": "auto",
                    "body": "Fix A.\n\n> Auto review by Model X",
                }
            ]
        }
        # Plan overrides body without signature -> must fail by inheriting voice='auto' from result
        plan_missing_sig = {
            "declared_count": 1,
            "comments": [{"issue_id": "issue-a", "body": "Fix A without signature."}],
        }
        errs = lint_result_and_plan(result, plan_missing_sig)
        self.assertTrue(any("does not end with '> Auto review by <model>'" in e for e in errs))

        # Duplicate issue_id, boolean count, missing declared_count
        plan_dup = {
            "declared_count": 2,
            "comments": [{"issue_id": "issue-a"}, {"issue_id": "issue-a"}],
        }
        self.assertTrue(any("is duplicated" in e for e in lint_result_and_plan(result, plan_dup)))

        plan_bool = {"declared_count": True, "comments": [{"issue_id": "issue-a"}]}
        self.assertTrue(any("non-negative integer" in e for e in lint_result_and_plan(result, plan_bool)))

        plan_no_count = {"comments": [{"issue_id": "issue-a"}]}
        self.assertTrue(any("non-negative integer" in e for e in lint_result_and_plan(result, plan_no_count)))

        # Missing voice on result when posting plan is present must fail
        result_no_voice = {"output_comments": [{"issue_id": "issue-a", "body": "Plain text."}]}
        self.assertTrue(
            any("missing required 'voice'" in e for e in lint_result_and_plan(result_no_voice, {"declared_count": 1, "comments": [{"issue_id": "issue-a"}]}))
        )


if __name__ == "__main__":
    unittest.main()
