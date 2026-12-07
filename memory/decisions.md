# Workshop Decision Log

Accepted workshop decisions with their rationale and reopen conditions. Items marked **Pending owner confirmation** ship with recommended defaults and can be flipped by the owner in a follow-up commit.

## Keep Five Mandatory Workbenches

- **Decision:** Run all five mandatory workbenches (`behavior-and-contracts`, `state-and-failure`, `security-and-privacy`, `design-and-maintainability`, `evidence-and-integration`) once across the frozen scope, and avoid per-cluster full fan-out unless a named risk justifies an extra pass.
- **Reason:** Independent lanes catch defects that single-lane reviews miss, while capping per-cluster fan-out avoids the 5x to 10x token multiplication observed in earlier multi-cluster runs.
- **Reopen when:** A controlled trial across representative PRs shows a smaller lane set matches verified defect recall without increasing valid author disputes.

## Public Repository Privacy Boundary

- **Decision:** Keep all private evidence, caches, consolidation logs, and `privacy-terms.txt` under git-ignored `local/`, and keep case-specific review outputs under git-ignored `review-work/`. Run `tools/check_workshop.py --require-privacy-terms` and `--scan-text` before pushing any PR.
- **Reason:** This repository is public. A non-leaking local terms scanner (`path:line` only, never echoing the matched term) prevents accidental disclosure of internal repository names, ticket IDs, or colleague handles.
- **Reopen when:** The repository visibility changes to private or a stronger secret-scanning tool replaces the local checker.

## Snapshot Script Validates Without Mutating Target Checkouts

- **Decision:** `capture_review_snapshot.py` remains strictly read-only and never runs `git fetch` against `--repo`. Any remote fetch happens inside a disposable snapshot clone under `review-work/`.
- **Reason:** `--repo` may point directly at the user's working checkout; running `git fetch` there modifies `.git/` refs and violates the read-only checkout authority rule.
- **Reopen when:** Target checkouts are exclusively accessed through isolated read-only mounts where ref writes cannot reach the user checkout.

## Pending Owner Confirmation: D1, Canonical Auto-Review Signature

- **Status:** Pending owner confirmation.
- **Recommended default:** End each automated finding with `> Auto review by <model display name>` (using the catalog display name of the model that produced the finding), while leaving personal-voice design comments and clean approvals unsigned.
- **Reason:** Recent reviews drifted across six signature variants; one consistent format distinguishes unvetted machine findings from personal architecture calls without hiding provenance.
- **Reopen when:** The owner selects a different fixed signature string or chooses to omit model attribution.

## Pending Owner Confirmation: D2, Model Families For Open-Ended Review Lanes

- **Status:** Pending owner confirmation.
- **Recommended default:** Follow the owner's global model-routing policy without duplicating a model table inside this workshop, and honor any model restriction stated in the request.
- **Reason:** Keeping model policy in one place avoids drift between global instructions and repo rules when catalog versions change.
- **Reopen when:** A specific workbench shows a reproducible recall or precision gap tied to one model family.

## Pending Owner Confirmation: D3, Linear Pull Request Stack Mode

- **Status:** Pending owner confirmation.
- **Recommended default:** Support linear pull request stacks inside `review-code-change` (layer-by-layer against parent head OIDs, one shared candidate ledger, first-failing-prefix placement) rather than creating a separate stack skill.
- **Reason:** Real reviews already inspect 2- to 12-PR stacks routinely, and a thin in-skill stack mode avoids maintaining duplicate intake, verification, and schema machinery.
- **Reopen when:** Non-linear PR graphs or cross-repository stack orchestration require a dedicated multi-PR workflow.

## Pending Owner Confirmation: D4, Consolidation Merge Policy

- **Status:** Pending owner confirmation.
- **Recommended default:** Consolidation passes open a PR and never merge it; the PR stays open for owner review and merge.
- **Reason:** Preserves human review over changes to shared workshop rules, checks, and fixtures.
- **Reopen when:** The owner explicitly authorizes automated merge under defined review and test gates.

## Pending Owner Confirmation: D5, Consolidation Cadence

- **Status:** Pending owner confirmation.
- **Recommended default:** Nightly consolidation pass, switching automatically to weekly after five consecutive idle skips (logged in that day's skip note).
- **Reason:** Active daily review usage benefits from fast feedback on author outcomes and owner corrections, while the five-day idle rule prevents noisy empty runs during quiet periods.
- **Reopen when:** Review volume drops permanently to occasional use or the owner asks to switch cadence manually.
