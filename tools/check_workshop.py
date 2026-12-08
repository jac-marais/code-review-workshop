#!/usr/bin/env python3
"""Run portable integrity checks for the code review workshop."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = ROOT / "library" / "raw"
# Generated review output and machine-local data can quote host paths and
# private prose. They are never part of a portable public release.
WORKING_DIRS = {
    ".git",
    "local",
    "review-work",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    "cache",
}
REFERENCE_DEFINITION = re.compile(
    r"(?m)^[ \t]{0,3}\[([^\]]+)\]:[ \t]*(<[^>]+>|\S+)"
)
HTML_TARGET = re.compile(r"(?i)\b(?:href|src)[ \t]*=[ \t]*(['\"])(.*?)\1")
LOCAL_MACHINE_PATH = re.compile(
    r"(?:/" r"Users/|/" r"home/|/private/" r"var/|/var/" r"folders/|~" r"/|"
    r"\b[A-Za-z]:[\\/](?:Users|Documents|Desktop|Temp)[\\/])"
)
PLACEHOLDER = re.compile(r"(?:PROJECT_NAME|FIRST_MILESTONE_TITLE|REPLACE_WITH_|\bTODO\b)")
GIST_URL = re.compile(r"https?://(?:www\.)?gist\.github\.com/\S+", re.IGNORECASE)
DELIVERY_PATH = re.compile(r"(?<![A-Za-z0-9_.-])(?:\.\.?/)?deliv" r"ery/")
PRIVATE_CLASSIFICATION = re.compile(
    r"(?:\"(?:class|redistribution)\"\s*:\s*\"[^\"]*\bprivate\b|"
    r"(?:class|redistribution)\s*:\s*private\b)",
    re.IGNORECASE,
)
RAW_SOURCE_PATH = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:\.\.?/)?library/" r"raw(?:/|\b)"
)
STALE_HUMAN_REVIEW_NAME = "human-review-" "code-change"
GENERATED_TEMPLATE_LINKS = {
    "01-cynic.md",
    "02-skeptic.md",
    "03-nyaya.md",
    "04-confucian.md",
    "05-stoic.md",
    "synthesis.md",
}


def is_raw(path: Path, root: Path | None = None) -> bool:
    raw_root = (root / "library" / "raw") if root is not None else RAW_ROOT
    return path.is_relative_to(raw_root)


def is_working_output(path: Path, root: Path | None = None) -> bool:
    check_path = path
    if root is not None:
        try:
            check_path = path.relative_to(root)
        except ValueError:
            check_path = path
    return any(part in WORKING_DIRS for part in check_path.parts)


def is_within_root(path: Path, root: Path | None = None) -> bool:
    base = (root or ROOT).resolve()
    try:
        path.resolve().relative_to(base)
    except ValueError:
        return False
    return True


def git_committable_paths(root: Path) -> list[Path] | None:
    """Return tracked and untracked-not-ignored paths when root is a Git worktree.

    Tracked paths are never filtered by WORKING_DIRS so an accidental
    `git add -f local/...` or `review-work/...` is still caught.
    """
    if not (root / ".git").exists():
        return None
    tracked_res = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-c", "-z"],
        check=False,
        capture_output=True,
    )
    others_res = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-o", "--exclude-standard", "-z"],
        check=False,
        capture_output=True,
    )
    if tracked_res.returncode != 0 or others_res.returncode != 0:
        return None
    paths: list[Path] = []
    for raw_name in tracked_res.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if not raw_name:
            continue
        candidate = root / raw_name
        if candidate.is_symlink() or candidate.exists():
            paths.append(candidate)
    for raw_name in others_res.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if not raw_name:
            continue
        candidate = root / raw_name
        if is_working_output(candidate, root):
            continue
        if candidate.is_symlink() or candidate.exists():
            paths.append(candidate)
    return sorted(set(paths))


def iter_candidate_paths(root: Path) -> list[Path]:
    """Return the committable candidate tree without ignored, generated, or VCS output."""
    git_paths = git_committable_paths(root)
    if git_paths is not None:
        return git_paths

    paths: list[Path] = []
    for directory, directories, files in os.walk(root, followlinks=False):
        current = Path(directory)
        directories[:] = [
            name for name in directories if not is_working_output(current / name, root)
        ]
        for name in files:
            path = current / name
            if not is_working_output(path, root):
                paths.append(path)
        for name in directories:
            path = current / name
            if path.is_symlink():
                paths.append(path)
    return sorted(paths)


def read_portable_text(path: Path) -> str | None:
    """Read a UTF-8 candidate without treating binary files as release text."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def git_tracked_paths(root: Path) -> set[Path]:
    """Return tracked paths when the candidate tree is a Git repository."""
    if not (root / ".git").exists():
        return set()
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=False,
        capture_output=True,
    )
    if result.returncode:
        return set()
    paths = {Path(name) for name in result.stdout.decode("utf-8").split("\0") if name}
    return {path for path in paths if (root / path).exists() or (root / path).is_symlink()}


def load_privacy_terms(terms_path: Path) -> list[str]:
    """Load non-empty, non-comment private terms from a local terms file."""
    terms: list[str] = []
    for raw_line in terms_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        terms.append(line)
    return terms


def compile_privacy_patterns(terms: list[str]) -> list[re.Pattern[str]]:
    """Compile case-insensitive patterns for private terms."""
    patterns: list[re.Pattern[str]] = []
    for term in terms:
        if "/" in term or any(ch.isspace() for ch in term):
            patterns.append(re.compile(re.escape(term), re.IGNORECASE))
        else:
            patterns.append(
                re.compile(
                    rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])",
                    re.IGNORECASE,
                )
            )
    return patterns


def privacy_match_lines(text: str, patterns: list[re.Pattern[str]]) -> list[int]:
    """Return 1-based line numbers containing at least one privacy term match."""
    if not patterns:
        return []
    matched_lines: list[int] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if any(pattern.search(line) for pattern in patterns):
            matched_lines.append(line_no)
    return matched_lines


def check_privacy_terms(
    errors: list[str],
    root: Path | None = None,
    *,
    terms_path: Path | None = None,
    require_terms: bool = False,
    candidates: list[Path] | None = None,
    notices: list[str] | None = None,
) -> tuple[list[re.Pattern[str]] | None, dict[Path, str]]:
    """Scan committable files and paths for local private terms without echoing any term."""
    candidate_root = root or ROOT
    resolved_terms = terms_path or (candidate_root / "local" / "privacy-terms.txt")
    redacted_labels: dict[Path, str] = {}
    if not resolved_terms.is_file():
        if require_terms:
            errors.append(f"missing privacy terms file: {resolved_terms}")
        elif notices is not None:
            notices.append(
                f"privacy-terms scan skipped: file not found ({resolved_terms})"
            )
        return None, redacted_labels

    try:
        terms = load_privacy_terms(resolved_terms)
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"unreadable privacy terms file: {resolved_terms}: {exc}")
        return None, redacted_labels

    patterns = compile_privacy_patterns(terms)
    if not patterns:
        return patterns, redacted_labels

    scan_paths = candidates if candidates is not None else iter_candidate_paths(candidate_root)
    resolved_terms_abs = resolved_terms.resolve()
    for index, path in enumerate(scan_paths, start=1):
        relative = path.relative_to(candidate_root)
        if path.exists() and path.resolve() == resolved_terms_abs:
            continue
        label = relative.as_posix()
        if privacy_match_lines(label, patterns):
            label = f"candidate #{index}"
            redacted_labels[relative] = label
            errors.append(f"path-name privacy match: {label}")
        if path.is_symlink() or not path.is_file():
            continue
        text = read_portable_text(path)
        if text is None:
            continue
        for line_no in privacy_match_lines(text, patterns):
            errors.append(f"privacy term match: {label}:{line_no}")
    return patterns, redacted_labels


def redact_error_paths(errors: list[str], redacted_labels: dict[Path, str]) -> list[str]:
    """Replace any privacy-matched relative path appearing in error strings with its safe label."""
    if not redacted_labels:
        return errors
    ordered = sorted(
        ((rel.as_posix(), label) for rel, label in redacted_labels.items()),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    sanitized: list[str] = []
    for err in errors:
        updated = err
        for raw_rel, label in ordered:
            if raw_rel in updated:
                updated = updated.replace(raw_rel, label)
        sanitized.append(updated)
    return sanitized


def redact_privacy_terms(
    errors: list[str], patterns: list[re.Pattern[str]] | None
) -> list[str]:
    """Mask any privacy term quoted inside error messages such as link targets."""
    if not patterns:
        return errors
    sanitized: list[str] = []
    for err in errors:
        updated = err
        for pattern in patterns:
            updated = pattern.sub("[redacted]", updated)
        sanitized.append(updated)
    return sanitized


def check_external_text(
    errors: list[str],
    text_path: Path,
    patterns: list[re.Pattern[str]] | None,
) -> None:
    """Scan an external text file (such as a PR body) for local paths and privacy terms."""
    if not text_path.is_file():
        errors.append(f"scan-text file not found: {text_path}")
        return
    try:
        text = text_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"unreadable scan-text file: {text_path}: {exc}")
        return

    for line_no, line in enumerate(text.splitlines(), start=1):
        if LOCAL_MACHINE_PATH.search(line):
            errors.append(f"machine-local path in text: {text_path}:{line_no}")
    if patterns:
        for line_no in privacy_match_lines(text, patterns):
            errors.append(f"privacy term match: {text_path}:{line_no}")


def check_release_safeguards(
    errors: list[str],
    root: Path | None = None,
    tracked_paths: set[Path] | None = None,
    candidates: list[Path] | None = None,
) -> None:
    """Reject local, stale, and private material from a public release."""
    candidate_root = root or ROOT
    scan_paths = candidates if candidates is not None else iter_candidate_paths(candidate_root)
    tracked = tracked_paths if tracked_paths is not None else git_tracked_paths(candidate_root)

    for path in scan_paths:
        relative = path.relative_to(candidate_root)
        if path.is_symlink():
            target = os.readlink(path)
            if os.path.isabs(target):
                errors.append(f"absolute symlink in candidate tree: {relative}")
            elif not is_within(candidate_root, path.resolve()):
                errors.append(f"symlink outside candidate tree: {relative}")
            continue

        text = read_portable_text(path)
        if text is None:
            continue
        if LOCAL_MACHINE_PATH.search(text):
            errors.append(f"machine-local path in portable text: {relative}")
        if GIST_URL.search(text):
            errors.append(f"stale Gist URL in candidate tree: {relative}")
        if relative != Path(".gitignore") and DELIVERY_PATH.search(text):
            errors.append(f"reference to removed delivery path: {relative}")
        if STALE_HUMAN_REVIEW_NAME in text:
            errors.append(f"stale human review skill name: {relative}")
        if relative in tracked and PRIVATE_CLASSIFICATION.search(text):
            errors.append(f"tracked private source classification: {relative}")
        if relative in tracked and RAW_SOURCE_PATH.search(text):
            errors.append(f"tracked private raw source path: {relative}")

    for relative in sorted(tracked):
        if relative.parts[:2] == ("library", "raw"):
            errors.append(f"tracked private raw source file: {relative}")
        if relative.parts[:1] in {("local",), ("review-work",)}:
            errors.append(f"tracked private working directory file: {relative}")


def is_within(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return False
    return True


def destination(value: str) -> str:
    value = value.strip()
    if value.startswith("<") and ">" in value:
        return value[1 : value.index(">")]
    escaped = False
    for index, character in enumerate(value):
        if escaped:
            escaped = False
            continue
        if character == "\\":
            escaped = True
            continue
        if character.isspace():
            return value[:index]
    return value


def markdown_targets(text: str) -> list[str]:
    """Extract inline, reference-definition, and raw-HTML link targets."""
    targets: list[str] = []
    cursor = 0
    while True:
        start = text.find("](", cursor)
        if start < 0:
            break
        index = start + 2
        content_start = index
        depth = 1
        escaped = False
        while index < len(text):
            character = text[index]
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
                if depth == 0:
                    targets.append(destination(text[content_start:index]))
                    index += 1
                    break
            index += 1
        cursor = max(index, start + 2)

    targets.extend(destination(match.group(2)) for match in REFERENCE_DEFINITION.finditer(text))
    targets.extend(match.group(2).strip() for match in HTML_TARGET.finditer(text))
    return targets


def check_json(
    errors: list[str], root: Path | None = None, candidates: list[Path] | None = None
) -> None:
    candidate_root = root or ROOT
    scan_paths = candidates if candidates is not None else iter_candidate_paths(candidate_root)
    for path in scan_paths:
        if path.suffix != ".json" or path.is_symlink() or not path.is_file():
            continue
        if not is_within_root(path, candidate_root):
            errors.append(f"out-of-workshop JSON file: {path.relative_to(candidate_root)}")
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors.append(f"invalid JSON: {path.relative_to(candidate_root)}: {exc}")


def check_markdown(
    errors: list[str], root: Path | None = None, candidates: list[Path] | None = None
) -> None:
    candidate_root = root or ROOT
    scan_paths = candidates if candidates is not None else iter_candidate_paths(candidate_root)
    for path in scan_paths:
        if path.suffix != ".md" or path.is_symlink() or not path.is_file():
            continue
        if not is_within_root(path, candidate_root):
            errors.append(f"out-of-workshop Markdown file: {path.relative_to(candidate_root)}")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"unreadable Markdown: {path.relative_to(candidate_root)}: {exc}")
            continue

        if not is_raw(path, candidate_root):
            if "—" in text or "–" in text:
                errors.append(f"dash character in authored text: {path.relative_to(candidate_root)}")
            if PLACEHOLDER.search(text):
                errors.append(f"unresolved template placeholder: {path.relative_to(candidate_root)}")

        for target in markdown_targets(text):
            target = target.strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = target.split("#", 1)[0].strip("<>")
            if not target:
                continue
            linked = (path.parent / unquote(target)).resolve()
            if not is_within_root(linked, candidate_root):
                errors.append(
                    f"out-of-workshop local link: {path.relative_to(candidate_root)} -> {target}"
                )
                continue
            if path.parent.name == "templates" and Path(target).name in GENERATED_TEMPLATE_LINKS:
                continue
            if not linked.exists():
                errors.append(
                    f"broken local link: {path.relative_to(candidate_root)} -> {target}"
                )


def check_harness_discoverability(errors: list[str], root: Path | None = None) -> None:
    """Confirm a harness can actually load the guidance and the mounted skills.

    A workshop whose skills and instructions are invisible to the agent passes
    every other check here while doing nothing, so this runs first among equals.
    """
    candidate_root = root or ROOT
    skills = candidate_root / ".agents" / "skills"
    if not skills.is_dir():
        errors.append("no .agents/skills directory: nothing is mounted")
        return

    mounted = sorted(p.name for p in skills.iterdir() if (p / "SKILL.md").is_file())
    if not mounted:
        errors.append("no skill under .agents/skills has a SKILL.md")

    claude_skills = candidate_root / ".claude" / "skills"
    if not claude_skills.exists():
        errors.append(
            "missing .claude/skills: Claude Code reads skills from there, so "
            f"{', '.join(mounted) or 'every mounted skill'} is undiscoverable. "
            "Link it with: ln -s ../.agents/skills .claude/skills"
        )
    elif claude_skills.resolve() != skills.resolve():
        errors.append(
            f".claude/skills resolves to {claude_skills.resolve()}, not .agents/skills, "
            "so a harness sees a different skill set than the workshop mounts"
        )

    agents_md = candidate_root / "AGENTS.md"
    claude_md = candidate_root / "CLAUDE.md"
    if not agents_md.is_file():
        errors.append("missing AGENTS.md: the workshop states no authority or routing")
    elif not claude_md.exists():
        errors.append(
            "missing CLAUDE.md: Claude Code loads that name, so AGENTS.md never "
            "reaches the agent. Link it with: ln -s AGENTS.md CLAUDE.md"
        )
    elif claude_md.resolve() != agents_md.resolve():
        errors.append("CLAUDE.md does not resolve to AGENTS.md, so the two can drift apart")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--privacy-terms",
        type=Path,
        default=None,
        help="Path to local privacy-terms.txt (defaults to <repo>/local/privacy-terms.txt).",
    )
    parser.add_argument(
        "--require-privacy-terms",
        action="store_true",
        help="Fail if the privacy terms file does not exist.",
    )
    parser.add_argument(
        "--scan-text",
        type=Path,
        action="append",
        default=[],
        help="Additional text file (such as a PR body) to scan for privacy terms and local paths.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    errors: list[str] = []
    notices: list[str] = []
    candidates = iter_candidate_paths(ROOT)
    check_harness_discoverability(errors)
    patterns, redacted_labels = check_privacy_terms(
        errors,
        terms_path=args.privacy_terms,
        require_terms=args.require_privacy_terms,
        candidates=candidates,
        notices=notices,
    )
    check_release_safeguards(errors, candidates=candidates)
    for text_path in args.scan_text:
        check_external_text(errors, text_path, patterns)
    check_json(errors, candidates=candidates)
    check_markdown(errors, candidates=candidates)
    errors = redact_privacy_terms(redact_error_paths(errors, redacted_labels), patterns)

    for notice in notices:
        print(notice, file=sys.stderr)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("workshop integrity checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
