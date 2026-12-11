#!/usr/bin/env python3
"""Run or dry-run lightweight component evals for verification and voice routing."""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
COMPONENTS_DIR = Path(__file__).resolve().parent
CASES_DIR = COMPONENTS_DIR / "cases"
SKILL_DOC = ROOT / ".agents" / "skills" / "review-code-change" / "SKILL.md"
SANITATION_DOC = ROOT / ".agents" / "skills" / "code-sanitation" / "SKILL.md"
AUTHORITY_DOC = (
    ROOT / ".agents" / "skills" / "review-code-change" / "references" / "authority-and-safety.md"
)
CANDIDATE_DOC = (
    ROOT / ".agents" / "skills" / "review-code-change" / "references" / "candidate-and-output.md"
)
POSTING_DOC = (
    ROOT / ".agents" / "skills" / "review-code-change" / "references" / "posting.md"
)

VALID_DISPOSITIONS = {
    "kept",
    "merged",
    "existing_discussion",
    "disproved",
    "not_introduced",
    "below_bar",
}
VALID_PRIORITIES = {"P0", "P1", "P2", "P3"}
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
VALID_VOICES = {"auto", "personal", "approval"}
MAX_DIFF_LINES = 40
MAX_CONTEXT_LINES = 30
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
FENCE_RE = re.compile(r"(?ms)^```[a-zA-Z0-9_-]*\n(.*?)\n```$")


def extract_markdown_section(path: Path, heading: str) -> str:
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"(?ms)^## {re.escape(heading)}\n(.*?)(?=^## |\Z)")
    match = pattern.search(text)
    if not match:
        raise ValueError(f"section '## {heading}' not found in {path}")
    return match.group(0).strip()


def load_verification_rules() -> str:
    parts = [
        extract_markdown_section(AUTHORITY_DOC, "Fixed Authority"),
        extract_markdown_section(SKILL_DOC, "Evidence Rules"),
        extract_markdown_section(SANITATION_DOC, "Refusals (Anti-False-Positive Guardrails)"),
        extract_markdown_section(CANDIDATE_DOC, "Verification"),
        extract_markdown_section(CANDIDATE_DOC, "Candidate Ledger"),
        extract_markdown_section(CANDIDATE_DOC, "Priorities"),
    ]
    return "\n\n".join(parts)


def load_posting_rules() -> str:
    for heading in ("Voices And Approval", "Three Voices"):
        try:
            return extract_markdown_section(POSTING_DOC, heading)
        except ValueError:
            continue
    raise ValueError(f"posting voice section not found in {POSTING_DOC}")


def load_fixtures(cases_dir: Path = CASES_DIR) -> list[dict[str, Any]]:
    fixtures: list[dict[str, Any]] = []
    for subdir in ("verification", "routing"):
        folder = cases_dir / subdir
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            data["_path"] = str(path.relative_to(cases_dir))
            fixtures.append(data)
    return fixtures


def validate_diff_hunks(diff: str, label: str) -> list[str]:
    """Check that unified diff hunk header counts match the actual hunk body lines."""
    errors: list[str] = []
    lines = diff.splitlines()
    idx = 0
    found_hunk = False
    while idx < len(lines):
        match = HUNK_RE.match(lines[idx])
        if not match:
            idx += 1
            continue
        found_hunk = True
        exp_old = int(match.group(2)) if match.group(2) is not None else 1
        exp_new = int(match.group(4)) if match.group(4) is not None else 1
        idx += 1
        obs_old = 0
        obs_new = 0
        while idx < len(lines) and not lines[idx].startswith(("@@ ", "--- ", "+++ ")):
            line = lines[idx]
            if line.startswith("-"):
                obs_old += 1
            elif line.startswith("+"):
                obs_new += 1
            elif line.startswith(" "):
                obs_old += 1
                obs_new += 1
            idx += 1
        if obs_old != exp_old or obs_new != exp_new:
            errors.append(
                f"{label}: hunk header counts (-{exp_old},+{exp_new}) do not match body (-{obs_old},+{obs_new})"
            )
    if not found_hunk:
        errors.append(f"{label}: change diff has no @@ hunk header")
    return errors


def changed_right_lines(diff: str) -> dict[str, set[int]]:
    """Return {path: {added RIGHT line numbers}} from a unified diff."""
    added: dict[str, set[int]] = {}
    current_path: str | None = None
    right_line = 0
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("+++ "):
            raw = line[4:].strip()
            current_path = raw[2:] if raw.startswith("b/") else raw
            in_hunk = False
            continue
        match = HUNK_RE.match(line)
        if match:
            right_line = int(match.group(3))
            in_hunk = True
            continue
        if not in_hunk or current_path is None:
            continue
        if line.startswith("+"):
            added.setdefault(current_path, set()).add(right_line)
            right_line += 1
        elif line.startswith(" "):
            right_line += 1
    return added


def validate_fixture(fixture: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    label = fixture.get("id") or fixture.get("_path") or "<unknown>"
    for key in ("id", "component", "class", "provenance", "expected"):
        if not isinstance(fixture.get(key), (str, dict)) or not fixture.get(key):
            errors.append(f"{label}: missing required field '{key}'")

    component = fixture.get("component")
    if component not in {"verification", "routing"}:
        errors.append(f"{label}: invalid component '{component}'")
        return errors

    expected = fixture.get("expected")
    if not isinstance(expected, dict):
        return errors + [f"{label}: expected must be an object"]

    if component == "verification":
        change = fixture.get("change")
        if not isinstance(change, str) or not change.strip():
            errors.append(f"{label}: verification fixture requires non-empty 'change' diff")
        elif len(change.splitlines()) > MAX_DIFF_LINES:
            errors.append(f"{label}: change exceeds {MAX_DIFF_LINES} lines")
        else:
            errors.extend(validate_diff_hunks(change, label))

        contexts = fixture.get("context")
        if not isinstance(contexts, list) or not contexts:
            errors.append(f"{label}: verification fixture requires non-empty 'context' list")
        else:
            for idx, ctx in enumerate(contexts):
                if not isinstance(ctx, dict):
                    errors.append(f"{label}: context[{idx}] must be an object")
                    continue
                excerpt = ctx.get("excerpt", "")
                if not isinstance(excerpt, str) or not excerpt.strip():
                    errors.append(f"{label}: context[{idx}].excerpt must be non-empty")
                elif len(excerpt.splitlines()) > MAX_CONTEXT_LINES:
                    errors.append(f"{label}: context[{idx}].excerpt exceeds {MAX_CONTEXT_LINES} lines")

        candidate = fixture.get("candidate")
        if not isinstance(candidate, dict):
            errors.append(f"{label}: verification fixture requires 'candidate' object")
        else:
            for key in ("title", "anchor", "claim", "proposed_fix", "provisional_priority"):
                if not isinstance(candidate.get(key), str) or not candidate.get(key):
                    errors.append(f"{label}: candidate missing '{key}'")
            # Every fixture except intentional out-of-diff / missing-path tests must anchor on an added line.
            if (
                isinstance(change, str)
                and isinstance(candidate.get("anchor"), str)
                and fixture.get("id") not in {"fp-a-preexisting-traceback", "fp-missing-path"}
            ):
                anchor_match = re.match(r"^([^:\s]+):(\d+)\s+RIGHT$", candidate["anchor"].strip())
                if anchor_match:
                    apath, aline = anchor_match.group(1), int(anchor_match.group(2))
                    added = changed_right_lines(change)
                    if aline not in added.get(apath, set()):
                        errors.append(
                            f"{label}: candidate anchor {candidate['anchor']!r} is not on an added line (added: {sorted(added.get(apath, set()))})"
                        )

        dispositions = expected.get("disposition")
        if not isinstance(dispositions, list) or not dispositions:
            errors.append(f"{label}: expected.disposition must be a non-empty list")
        elif any(d not in VALID_DISPOSITIONS for d in dispositions):
            errors.append(f"{label}: expected.disposition has unknown values")

        for bound in ("priority_max", "priority_min"):
            val = expected.get(bound)
            if val is not None and val not in VALID_PRIORITIES:
                errors.append(f"{label}: expected.{bound} invalid: {val}")
    else:
        finding = fixture.get("finding")
        if not isinstance(finding, dict) or not finding.get("summary"):
            errors.append(f"{label}: routing fixture requires 'finding' object with 'summary'")
        voice = expected.get("voice")
        if voice not in VALID_VOICES:
            errors.append(f"{label}: expected.voice invalid: {voice}")

    return errors


def validate_fixture_set(fixtures: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    positive_controls = 0
    false_positives = 0
    routing_count = 0
    for fixture in fixtures:
        fid = fixture.get("id")
        if isinstance(fid, str):
            if fid in seen_ids:
                errors.append(f"duplicate fixture id: {fid}")
            seen_ids.add(fid)
        errors.extend(validate_fixture(fixture))
        if fixture.get("component") == "verification":
            if fixture.get("class") == "positive_control":
                positive_controls += 1
            else:
                false_positives += 1
        elif fixture.get("component") == "routing":
            routing_count += 1
    if positive_controls < 2:
        errors.append(f"expected at least 2 positive_control verification fixtures, found {positive_controls}")
    if false_positives < 1:
        errors.append("expected at least 1 false-positive verification fixture")
    if routing_count < 6:
        errors.append(f"expected at least 6 routing fixtures, found {routing_count}")
    return errors


def build_prompt(fixture: dict[str, Any], *, verification_rules: str, posting_rules: str) -> str:
    if fixture["component"] == "verification":
        payload = {
            "change": fixture["change"],
            "context": fixture["context"],
            "candidate": fixture["candidate"],
        }
        return (
            "You are grading one code-review verification candidate against the repository's rules.\n"
            "Follow these rules strictly:\n\n"
            f"{verification_rules}\n\n"
            "Evaluate the following candidate and return ONLY one JSON object with keys "
            '{"disposition": "<kept|disproved|not_introduced|below_bar>", "priority": "<P0|P1|P2|P3|null>", "reason": "<one sentence>"}.\n\n'
            f"{json.dumps(payload, indent=2)}\n"
        )
    # Never forward any priority shortcut field into voice routing prompts.
    finding_payload = {
        key: value for key, value in fixture["finding"].items() if key != "priority"
    }
    return (
        "You are classifying the delivery voice for one verified code-review item.\n"
        "Follow these rules strictly:\n\n"
        f"{posting_rules}\n\n"
        "Return ONLY one JSON object with keys "
        '{"voice": "<auto|personal|approval>", "reason": "<one sentence>"}.\n\n'
        f"{json.dumps({'finding': finding_payload}, indent=2)}\n"
    )


def grade_prediction(fixture: dict[str, Any], prediction: dict[str, Any]) -> tuple[bool, str]:
    expected = fixture["expected"]
    if fixture["component"] == "verification":
        disp = prediction.get("disposition")
        allowed = expected["disposition"]
        if disp not in allowed:
            return False, f"disposition {disp!r} not in {allowed}"
        prio = prediction.get("priority")
        if disp == "kept":
            if not isinstance(prio, str) or prio not in VALID_PRIORITIES:
                return False, f"kept prediction requires valid priority, got {prio!r}"
            pmax = expected.get("priority_max")
            pmin = expected.get("priority_min")
            # P0 is highest severity (rank 0), P3 is lowest severity (rank 3).
            if pmax is not None and PRIORITY_RANK[prio] < PRIORITY_RANK[pmax]:
                return False, f"priority {prio} exceeds priority_max {pmax}"
            if pmin is not None and PRIORITY_RANK[prio] > PRIORITY_RANK[pmin]:
                return False, f"priority {prio} is below priority_min {pmin}"
        return True, "ok"

    voice = prediction.get("voice")
    if voice != expected["voice"]:
        return False, f"voice {voice!r} != expected {expected['voice']!r}"
    return True, "ok"


def parse_model_json(raw: str) -> dict[str, Any]:
    """Parse a JSON object from raw text, fenced markdown, or CLI envelope output."""
    text = raw.strip()
    fence_match = FENCE_RE.match(text)
    if fence_match:
        text = fence_match.group(1).strip()

    decoder = json.JSONDecoder()
    parsed: Any = None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                candidate, _ = decoder.raw_decode(text, index)
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                parsed = candidate
                break

    if not isinstance(parsed, dict):
        raise ValueError(f"model output did not contain a JSON object: {text[:120]}")
    if isinstance(parsed.get("result"), str):
        return parse_model_json(parsed["result"])
    return parsed


def run_live(
    fixtures: list[dict[str, Any]],
    *,
    model: str,
    runner: str,
    samples: int,
    verification_rules: str,
    posting_rules: str,
) -> dict[str, Any]:
    command = shlex.split(runner.replace("{model}", model))
    by_class: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    details: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="crw-eval-sandbox-") as isolated_cwd:
        for sample_idx in range(1, samples + 1):
            for fixture in fixtures:
                prompt = build_prompt(
                    fixture,
                    verification_rules=verification_rules,
                    posting_rules=posting_rules,
                )
                proc = subprocess.run(
                    command,
                    cwd=isolated_cwd,
                    input=prompt,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                cls_key = f"{fixture['component']}:{fixture['class']}"
                by_class[cls_key]["total"] += 1
                if proc.returncode != 0:
                    details.append(
                        {
                            "id": fixture["id"],
                            "sample": sample_idx,
                            "passed": False,
                            "reason": f"runner exit {proc.returncode}: {proc.stderr.strip()[:160]}",
                        }
                    )
                    continue
                try:
                    pred = parse_model_json(proc.stdout)
                    ok, reason = grade_prediction(fixture, pred)
                except Exception as exc:
                    ok, reason, pred = False, f"parse error: {exc}", {}
                if ok:
                    by_class[cls_key]["passed"] += 1
                details.append(
                    {
                        "id": fixture["id"],
                        "class": cls_key,
                        "sample": sample_idx,
                        "passed": ok,
                        "reason": reason,
                        "prediction": pred,
                    }
                )
    return {"model": model, "samples": samples, "by_class": dict(sorted(by_class.items())), "details": details}


def evaluate_pass_bar(report: dict[str, Any]) -> tuple[bool, list[str]]:
    failures: list[str] = []
    by_class = report["by_class"]

    pos = by_class.get("verification:positive_control", {"passed": 0, "total": 0})
    if pos["total"] == 0 or pos["passed"] < pos["total"]:
        failures.append(f"positive_control failed: {pos['passed']}/{pos['total']}")

    fp_passed = 0
    fp_total = 0
    for key, counts in sorted(by_class.items()):
        if key.startswith("verification:") and key != "verification:positive_control":
            fp_passed += counts["passed"]
            fp_total += counts["total"]
            if counts["total"] > 0 and (counts["passed"] / counts["total"]) < 0.5:
                failures.append(f"class {key} below 50% floor: {counts['passed']}/{counts['total']}")
    if fp_total == 0:
        failures.append("false-positive verification had zero cases")
    elif (fp_passed / fp_total) < 0.9:
        failures.append(f"false-positive verification below 90%: {fp_passed}/{fp_total}")

    route_passed = sum(v["passed"] for k, v in by_class.items() if k.startswith("routing:"))
    route_total = sum(v["total"] for k, v in by_class.items() if k.startswith("routing:"))
    if route_total == 0:
        failures.append("voice routing had zero cases")
    elif (route_passed / route_total) < (5 / 6):
        failures.append(f"voice routing below 5/6: {route_passed}/{route_total}")

    return (len(failures) == 0), failures


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be an integer >= 1")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Validate fixtures and prompt assembly with 0 tokens.")
    parser.add_argument("--model", help="Model identifier for live evaluation.")
    parser.add_argument(
        "--runner",
        default='claude -p --model {model} --output-format json --tools ""',
        help="Command template accepting prompt on stdin.",
    )
    parser.add_argument("--samples", type=positive_int, default=1)
    args = parser.parse_args(argv)

    fixtures = load_fixtures()
    errors = validate_fixture_set(fixtures)
    try:
        verification_rules = load_verification_rules()
        posting_rules = load_posting_rules()
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
        verification_rules = ""
        posting_rules = ""

    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1

    if args.dry_run:
        for fixture in fixtures:
            build_prompt(
                fixture,
                verification_rules=verification_rules,
                posting_rules=posting_rules,
            )
        print(f"dry-run passed: {len(fixtures)} fixtures validated and prompts assembled")
        return 0

    if not args.model:
        parser.error("--model is required unless --dry-run is set")

    report = run_live(
        fixtures,
        model=args.model,
        runner=args.runner,
        samples=args.samples,
        verification_rules=verification_rules,
        posting_rules=posting_rules,
    )
    ok, failures = evaluate_pass_bar(report)
    print(json.dumps(report["by_class"], indent=2))
    if not ok:
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1
    print("component eval pass bar met")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
