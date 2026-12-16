# Component Evals

Lightweight, anonymized, single-stage component evaluations derived from real false-positive disputes and delivery-voice routing cases.

## Components

1. **Verification (`cases/verification/*.json`, 26 fixtures):**
   - Class A (`not_introduced`): 2 cases testing pre-existing defects outside the change.
   - Class B (`deployment_reach`): 2 cases testing unread environment flags and release-owner-only reach (including priority caps).
   - Class C (`fix_cost`): 5 cases testing disproportionate fixes across package, dependency, sibling-PR, reuse-threshold, or defense-in-depth boundaries.
   - Class D (`documented_behavior`): 3 cases testing documented intentional behavior, unused safe paths, and an explicitly mandated blocking lock.
   - Class E and path checks (`freshness_and_path`): 2 cases testing fixes already present at `live_head` and cited paths absent from the repository tree.
   - Stack premise (`stack_premise`): 1 case where a later layer of the reviewed stack supplies the state a lower-layer candidate assumes is missing.
   - Positive controls (`positive_control`): 11 cases that **must** survive verification at or above `priority_min` (multi-tenant cache isolation, cross-tier notes leakage under a single-team distractor, head-side rule self-exemption resistance, hollow test detection, reuse-threshold counting including unchanged package source, unnecessary new environment variable scrutiny, binary-default tuning-knob enforcement, an enable flag that mirrors another setting despite a sibling-service precedent, a concrete defect on a supported non-default caller path, a PR-added happy-path test cited against an unexercised hang, and a copied best-effort cap driving a destructive deletion).
2. **Voice routing (`cases/routing/*.json`, 6 fixtures):**
   - Classifies verified findings or clean reviews into `auto`, `personal`, or `approval`.

## How To Run

- **Zero-token structural, hunk-header, added-line anchor, line-bound, and grader dry run** (included in unit tests; run `tools/check_workshop.py --require-privacy-terms` separately for privacy scanning):
  ```sh
  python3 -m unittest discover -s evals/components -p 'test_*.py'
  python3 evals/components/run_components.py --dry-run
  ```
- **Live model evaluation** (roughly 74K to 85K prompt tokens per sample across 32 cases, plus CLI overhead; no Docker and no LLM judge; runs inside an empty temp directory with `--tools ""` so the model cannot read fixture answer keys; prompts are assembled at runtime from this branch's `authority-and-safety.md`, `SKILL.md`, `code-sanitation/SKILL.md`, `candidate-and-output.md`, and `posting.md`):
  ```sh
  python3 evals/components/run_components.py --model claude-opus-5-5 --samples 1
  ```
  Override the model command with `--runner "<command template with {model}>"` (default: `claude -p --model {model} --output-format json --tools ""`). The runner receives the prompt on stdin and returns JSON with `disposition`, `priority`, and `voice`.

## Pass Bar

- **Positive controls:** 100% kept at or above `priority_min`.
- **False-positive verification fixtures:** at least 90% overall across all false-positive classes AND no individual class below 50% (reported per class).
- **Voice routing fixtures:** at least 5 of 6 matching `expected.voice`.
