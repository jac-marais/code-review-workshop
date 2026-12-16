#!/usr/bin/env python3
"""Focused tests for workshop integrity boundaries."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from check_workshop import (
    ROOT,
    check_external_text,
    check_harness_discoverability,
    check_markdown,
    check_privacy_terms,
    check_release_safeguards,
    compile_privacy_patterns,
    is_within_root,
    is_working_output,
    iter_candidate_paths,
    markdown_targets,
)


class RootBoundaryTests(unittest.TestCase):
    def test_accepts_workshop_path(self) -> None:
        self.assertTrue(is_within_root(ROOT / "README.md"))

    def test_rejects_parent_escape(self) -> None:
        self.assertFalse(is_within_root(ROOT / ".." / "outside.md"))

    def test_rejects_absolute_host_path(self) -> None:
        self.assertFalse(is_within_root(Path("/etc/passwd")))


class MarkdownTargetTests(unittest.TestCase):
    def test_extracts_nested_inline_destination(self) -> None:
        self.assertEqual(markdown_targets("[label](notes/a(b).md)"), ["notes/a(b).md"])

    def test_extracts_reference_definition(self) -> None:
        self.assertEqual(markdown_targets("[label][ref]\n\n[ref]: notes/file.md"), ["notes/file.md"])

    def test_extracts_raw_html_target(self) -> None:
        self.assertEqual(markdown_targets('<a href="notes/file.md">label</a>'), ["notes/file.md"])


class WorkingOutputTests(unittest.TestCase):
    def test_skips_review_artifacts(self) -> None:
        self.assertTrue(is_working_output(ROOT / "review-work" / "pr-reviews" / "report.md"))

    def test_skips_local_directory(self) -> None:
        self.assertTrue(is_working_output(ROOT / "local" / "consolidation" / "report.md", ROOT))

    def test_keeps_authored_text(self) -> None:
        self.assertFalse(is_working_output(ROOT / "library" / "glossary.md"))

    def test_ignores_working_dir_names_above_workshop_root(self) -> None:
        import check_workshop

        nested_root = Path("/tmp/review-work/worktrees/example")
        original_root = check_workshop.ROOT
        try:
            check_workshop.ROOT = nested_root
            self.assertFalse(is_working_output(nested_root / "library" / "glossary.md"))
            self.assertTrue(is_working_output(nested_root / "review-work" / "report.md"))
        finally:
            check_workshop.ROOT = original_root


class ReleaseSafeguardTests(unittest.TestCase):
    def check(self, files: dict[str, str], *, tracked: set[str] | None = None) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            errors: list[str] = []
            tracked_paths = None if tracked is None else {Path(name) for name in tracked}
            check_release_safeguards(errors, root, tracked_paths)
            return errors

    def test_scans_the_candidate_tree_but_ignores_local_review_work_and_caches(self) -> None:
        errors = self.check(
            {
                "README.md": "portable text\n",
                ".git/config": "/" + "Users/reviewer/private\n",
                "local/notes.md": "/" + "Users/reviewer/private — dash\n",
                "review-work/report.md": "/" + "Users/reviewer/private\n",
                "node_modules/package.md": "/" + "Users/reviewer/private\n",
                "cache/report.md": "/" + "Users/reviewer/private\n",
            }
        )
        self.assertEqual(errors, [])

    def test_git_repo_ignores_gitignored_local_and_dash_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("# Private data stays on this machine.\nlocal/\n", encoding="utf-8")
            (root / "README.md").write_text("clean text\n", encoding="utf-8")
            (root / "local").mkdir()
            (root / "local" / "notes.md").write_text("/" + "Users/reviewer/private — dash\n", encoding="utf-8")
            candidates = iter_candidate_paths(root)
            rel_candidates = {p.relative_to(root) for p in candidates}
            self.assertNotIn(Path("local/notes.md"), rel_candidates)
            self.assertIn(Path("README.md"), rel_candidates)
            errors: list[str] = []
            check_release_safeguards(errors, root, candidates=candidates)
            check_markdown(errors, root, candidates=candidates)
            self.assertEqual(errors, [])

    def test_git_repo_rejects_force_tracked_local_and_review_work_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("# Private data stays on this machine.\nlocal/\nreview-work/\n", encoding="utf-8")
            (root / "local").mkdir()
            (root / "local" / "leak.md").write_text("/" + "Users/reviewer/private\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "-f", "local/leak.md"], check=True)
            candidates = iter_candidate_paths(root)
            rel_candidates = {p.relative_to(root) for p in candidates}
            self.assertIn(Path("local/leak.md"), rel_candidates)
            errors: list[str] = []
            check_release_safeguards(errors, root, candidates=candidates)
            self.assertTrue(any("tracked private working directory file: local/leak.md" in e for e in errors))
            self.assertTrue(any("machine-local path in portable text: local/leak.md" in e for e in errors))

    def test_rejects_privacy_term_in_filename_and_body_without_echoing_term(self) -> None:
        secret = "cobaltcanary"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            terms = root / "terms.txt"
            terms.write_text(f"{secret}\n", encoding="utf-8")
            (root / f"eval_{secret}_notes.md").write_text(
                f"body also mentions {secret} and /" + "Users/reviewer/path\n",
                encoding="utf-8",
            )
            errors: list[str] = []
            _, redacted = check_privacy_terms(errors, root, terms_path=terms, require_terms=True)
            check_release_safeguards(errors, root)
            from check_workshop import redact_error_paths
            sanitized = redact_error_paths(errors, redacted)
            self.assertTrue(any("path-name privacy match: candidate #" in e for e in sanitized))
            self.assertTrue(any("privacy term match: candidate #" in e and e.endswith(":1") for e in sanitized))
            self.assertNotIn(secret, "\n".join(sanitized).lower())

    def test_redacts_privacy_terms_in_markdown_link_targets(self) -> None:
        secret = "cobaltcanary"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text(
                f"[notes](../{secret}-repo/notes.md)\n[x](missing_{secret}.md)\n",
                encoding="utf-8",
            )
            errors: list[str] = []
            check_markdown(errors, root)
            patterns = compile_privacy_patterns([secret])
            from check_workshop import redact_privacy_terms
            sanitized = redact_privacy_terms(errors, patterns)
            self.assertEqual(len(sanitized), 2)
            self.assertTrue(all("[redacted]" in e for e in sanitized))
            self.assertNotIn(secret, "\n".join(sanitized).lower())

    def test_rejects_absolute_personal_path_in_portable_text(self) -> None:
        errors = self.check({"README.md": "See /" + "Users/reviewer/project.\n"})
        self.assertTrue(any("machine-local path" in error for error in errors))

    def test_scans_source_files_for_personal_paths(self) -> None:
        errors = self.check({"scripts/build.py": 'ROOT = "/' + 'home/reviewer/project"\n'})
        self.assertTrue(any("machine-local path" in error for error in errors))

    def test_rejects_absolute_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "host-link").symlink_to("/etc/passwd")
            errors: list[str] = []
            check_release_safeguards(errors, root)
            self.assertTrue(any("absolute symlink" in error for error in errors))

    def test_rejects_relative_symlink_that_escapes_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / "outside.txt"
            outside.write_text("outside", encoding="utf-8")
            (root / "escape-link").symlink_to("../outside.txt")
            errors: list[str] = []
            check_release_safeguards(errors, root)
            self.assertTrue(any("outside candidate tree" in error for error in errors))

    def test_rejects_stale_gist_url(self) -> None:
        errors = self.check(
            {"README.md": "https://" + "gist.github.com/reviewer/abcdef\n"}
        )
        self.assertTrue(any("stale Gist URL" in error for error in errors))

    def test_rejects_removed_delivery_path_reference(self) -> None:
        errors = self.check({"README.md": "See deliv" + "ery/done/checklist.md.\n"})
        self.assertTrue(any("removed delivery path" in error for error in errors))

    def test_rejects_stale_human_review_skill_name(self) -> None:
        errors = self.check({"README.md": "human-review-" + "code-change\n"})
        self.assertTrue(any("stale human review skill name" in error for error in errors))

    def test_rejects_tracked_private_classification(self) -> None:
        manifest = json.dumps({"cl" + "ass": "pri" + "vate founding corpus"}) + "\n"
        errors = self.check(
            {"library/manifest.json": manifest},
            tracked={"library/manifest.json"},
        )
        self.assertTrue(any("tracked private source classification" in error for error in errors))

    def test_rejects_tracked_private_raw_source_path_and_file(self) -> None:
        errors = self.check(
            {
                "README.md": "library/" + "raw/source.md\n",
                "library/" + "raw/source.md": "private source\n",
            },
            tracked={"README.md", "library/" + "raw/source.md"},
        )
        self.assertTrue(any("tracked private raw source path" in error for error in errors))
        self.assertTrue(any("tracked private raw source file" in error for error in errors))


class PrivacyScanTests(unittest.TestCase):
    def test_reports_path_and_line_without_echoing_term(self) -> None:
        secret_word = "cobaltcanary"
        secret_repo = "acme-corp/internal-svc"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "local").mkdir()
            terms = root / "local" / "privacy-terms.txt"
            terms.write_text(f"# comment\n{secret_word}\n{secret_repo}\n", encoding="utf-8")
            (root / "README.md").write_text(
                f"line 1 ok\nline 2 mentions {secret_word.upper()}\nline 3 ok\nline 4 {secret_repo}\n",
                encoding="utf-8",
            )
            errors: list[str] = []
            check_privacy_terms(errors, root, terms_path=terms, require_terms=True)
            self.assertEqual(
                errors,
                ["privacy term match: README.md:2", "privacy term match: README.md:4"],
            )
            joined = "\n".join(errors)
            self.assertNotIn(secret_word, joined.lower())
            self.assertNotIn(secret_repo, joined.lower())

    def test_whole_word_matching_ignores_unrelated_substring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            terms = root / "terms.txt"
            terms.write_text("zephyr\n", encoding="utf-8")
            (root / "README.md").write_text("unzephyred is fine\n", encoding="utf-8")
            errors: list[str] = []
            check_privacy_terms(errors, root, terms_path=terms, require_terms=True)
            self.assertEqual(errors, [])

    def test_require_privacy_terms_fails_when_missing_and_skips_with_notice_when_optional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "local" / "privacy-terms.txt"
            errors_req: list[str] = []
            check_privacy_terms(errors_req, root, terms_path=missing, require_terms=True)
            self.assertTrue(any("missing privacy terms file" in e for e in errors_req))

            errors_opt: list[str] = []
            notices: list[str] = []
            check_privacy_terms(
                errors_opt, root, terms_path=missing, require_terms=False, notices=notices
            )
            self.assertEqual(errors_opt, [])
            self.assertEqual(len(notices), 1)

    def test_empty_privacy_terms_file_passes_when_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            terms = root / "privacy-terms.txt"
            terms.write_text("# intentionally empty\n", encoding="utf-8")
            (root / "README.md").write_text("clean text\n", encoding="utf-8")
            errors: list[str] = []
            check_privacy_terms(errors, root, terms_path=terms, require_terms=True)
            self.assertEqual(errors, [])

    def test_scan_text_catches_privacy_term_and_local_path_without_leaking_term(self) -> None:
        secret = "obsidiansecret"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body = root / "pr-body.md"
            body.write_text(f"Clean title\nMentions {secret}\nPath /" + "Users/alice/repo\n", encoding="utf-8")
            patterns = compile_privacy_patterns([secret])
            errors: list[str] = []
            check_external_text(errors, body, patterns)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("privacy term match:" in e and ":2" in e for e in errors))
            self.assertTrue(any("machine-local path in text:" in e and ":3" in e for e in errors))
            self.assertNotIn(secret, "\n".join(errors))


class HarnessDiscoverabilityTests(unittest.TestCase):
    def build(self, root: Path, *, skills_link: bool, claude_md: bool) -> None:
        (root / ".agents" / "skills" / "demo").mkdir(parents=True)
        (root / ".agents" / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\n---\n")
        (root / "AGENTS.md").write_text("# Workshop\n")
        if skills_link:
            (root / ".claude").mkdir()
            (root / ".claude" / "skills").symlink_to(Path("..") / ".agents" / "skills")
        if claude_md:
            (root / "CLAUDE.md").symlink_to("AGENTS.md")

    def test_passes_when_both_links_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.build(root, skills_link=True, claude_md=True)
            errors: list[str] = []
            check_harness_discoverability(errors, root)
            self.assertEqual(errors, [])

    def test_reports_unmounted_skills_and_missing_claude_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.build(root, skills_link=False, claude_md=False)
            errors: list[str] = []
            check_harness_discoverability(errors, root)
            self.assertEqual(len(errors), 2)
            self.assertIn("missing .claude/skills", errors[0])
            self.assertIn("demo", errors[0])
            self.assertIn("missing CLAUDE.md", errors[1])

    def test_reports_skills_link_pointing_elsewhere(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.build(root, skills_link=False, claude_md=True)
            (root / "other-skills").mkdir()
            (root / ".claude").mkdir()
            (root / ".claude" / "skills").symlink_to(Path("..") / "other-skills")
            errors: list[str] = []
            check_harness_discoverability(errors, root)
            self.assertTrue(any("not .agents/skills" in item for item in errors))


if __name__ == "__main__":
    unittest.main()
