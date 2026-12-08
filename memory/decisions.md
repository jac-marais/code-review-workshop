# Workshop Decision Log

Rationale and reopen conditions for workshop decisions. Rules live in their owning files (`AGENTS.md`, `methods/consolidation.md`, and the skills) and are linked here rather than repeated. Items marked **Pending owner confirmation** ship with recommended defaults.

## Keep Five Mandatory Workbenches

- **Owner:** [`.agents/skills/review-code-change/SKILL.md`](../.agents/skills/review-code-change/SKILL.md)
- **Reason:** Independent lanes catch defects single-lane reviews miss, while capping per-cluster fan-out avoids the 5x to 10x token multiplication observed in earlier multi-cluster runs.
- **Reopen when:** A controlled trial across representative PRs shows a smaller lane set matches verified defect recall without increasing valid author disputes.

## Public Repository Privacy Boundary

- **Owner:** [`AGENTS.md`](../AGENTS.md) and [`tools/check_workshop.py`](../tools/check_workshop.py)
- **Reason:** A non-leaking local terms scanner (`path:line` only, never echoing matched terms) prevents accidental disclosure of private repository names, ticket IDs, or colleague handles on a public repo.
- **Reopen when:** Repository visibility changes to private or a stronger secret-scanning tool replaces the local checker.

## Snapshot Script Validates Without Mutating Target Checkouts

- **Owner:** [`.agents/skills/review-code-change/scripts/capture_review_snapshot.py`](../.agents/skills/review-code-change/scripts/capture_review_snapshot.py)
- **Reason:** `--repo` may point at the user's working checkout; running `git fetch` there modifies `.git/` refs and violates read-only checkout authority. Remote fetches belong in a disposable snapshot clone under `review-work/`.
- **Reopen when:** Target checkouts are accessed exclusively through isolated read-only mounts where ref writes cannot reach the user checkout.

## Pending Owner Confirmation: D1, Canonical Auto-Review Signature

- **Status:** Pending owner confirmation.
- **Recommended default:** End each automated finding with `> Auto review by <model display name>` while leaving personal-voice design comments and clean approvals unsigned.
- **Reason:** Recent reviews drifted across six signature variants; one consistent format distinguishes unvetted machine findings from personal architecture calls.
- **Reopen when:** The owner selects a different fixed signature string or chooses to omit model attribution.

## Pending Owner Confirmation: D2, Model Families For Open-Ended Review Lanes

- **Status:** Pending owner confirmation.
- **Recommended default:** Defer model selection to the owner's global model-routing policy without duplicating a model table inside this workshop, and honor any model restriction stated in the request.
- **Reason:** Keeping model policy in one place prevents drift when catalog versions change.
- **Reopen when:** A specific workbench shows a reproducible recall or precision gap tied to one model family.

## Pending Owner Confirmation: D3, Linear Pull Request Stack Mode

- **Status:** Pending owner confirmation.
- **Recommended default:** Support linear pull request stacks inside `review-code-change` (layer-by-layer against parent head OIDs, one shared candidate ledger, first-failing-prefix placement) rather than creating a separate stack skill.
- **Reason:** Reviews routinely inspect multi-PR stacks, and an in-skill mode avoids duplicating intake, verification, and schema machinery.
- **Reopen when:** Non-linear PR graphs or cross-repository stack orchestration require a dedicated multi-PR workflow.

## Pending Owner Confirmation: D4, Consolidation Merge Policy

- **Status:** Pending owner confirmation.
- **Owner:** [`methods/consolidation.md`](../methods/consolidation.md) (PR-only default; coordinator merges only when explicitly authorized).
- **Reason:** Preserves human review over changes to shared workshop rules, checks, and fixtures.
- **Reopen when:** The owner authorizes automated merge under explicit review and test gates.

## Pending Owner Confirmation: D5, Consolidation Cadence

- **Status:** Pending owner confirmation.
- **Owner:** [`methods/consolidation.md`](../methods/consolidation.md) (nightly default with five-consecutive-idle-skip switch to weekly).
- **Reason:** Daily review usage benefits from fast feedback on comment outcomes and owner corrections, while the idle switch avoids empty runs during quiet periods.
- **Reopen when:** Review volume drops permanently to occasional use or the owner requests a manual cadence switch.
