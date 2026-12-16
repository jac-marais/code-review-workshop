# Workshop Decision Log

Rationale and reopen conditions for workshop decisions. Rules live in their owning files (`AGENTS.md`, `methods/consolidation.md`, and the skills) and are linked here rather than repeated. Items marked **Pending owner confirmation** ship with recommended defaults.

## Keep Six Mandatory Workbenches (Including Dedicated Code Sanitation Personality)

- **Owner:** [`.agents/skills/review-code-change/SKILL.md`](../.agents/skills/review-code-change/SKILL.md) and [`.agents/skills/code-sanitation/SKILL.md`](../.agents/skills/code-sanitation/SKILL.md)
- **Reason:** Five core lanes cover behavior, state, security, robustness, and evidence; adding a dedicated `code-sanitation` personality lane hunts AI code slop with explicit anti-false-positive refusals so reviewed PRs earn Spotless reports without diluting the other lanes. Capping per-cluster fan-out avoids the 5x to 10x token multiplication observed in earlier multi-cluster runs.
- **Reopen when:** A controlled trial across representative PRs shows a smaller lane set matches verified defect and slop recall without increasing valid author disputes.

## Public Repository Privacy Boundary

- **Owner:** [`AGENTS.md`](../AGENTS.md) and [`tools/check_workshop.py`](../tools/check_workshop.py)
- **Reason:** A non-leaking local terms scanner (redacting matched paths and masking matched terms across all error output) prevents accidental disclosure of private repository names, ticket IDs, or colleague handles on a public repo.
- **Reopen when:** Repository visibility changes to private or a stronger secret-scanning tool replaces the local checker.

## Snapshot Script Validates Without Mutating Target Checkouts

- **Owner:** [`.agents/skills/review-code-change/scripts/capture_review_snapshot.py`](../.agents/skills/review-code-change/scripts/capture_review_snapshot.py)
- **Reason:** `--repo` may point at the user's working checkout; running `git fetch` there modifies `.git/` refs and violates read-only checkout authority. Remote fetches belong in a disposable snapshot clone under `review-work/`.
- **Reopen when:** Target checkouts are accessed exclusively through isolated read-only mounts where ref writes cannot reach the user checkout.

## D4, Consolidation Merge Policy (Authorized By Owner, 2026-12-07)

- **Status:** Authorized by owner.
- **Owner:** [`methods/consolidation.md`](../methods/consolidation.md)
- **Reason:** Requiring a fresh-eyes independent review loop to reach zero real issues, alongside passing unit tests, privacy scans, and a claims check, lets the coordinator merge low-risk workshop improvements automatically without bottlenecking on manual clicks.
- **Reopen when:** An automated merge introduces a regression or leaks private metadata, or the owner revokes auto-merge authority.

## D6, Autonomous Cross-Family Packet Council And Local Standing Orders (Authorized By Owner)

- **Status:** Authorized by owner.
- **Owner:** [`methods/consolidation.md`](../methods/consolidation.md)
- **Reason:** Non-trivial workshop upgrades benefit from independent critique across distinct model families reading one self-contained packet (minimizing redundant tool calls and overfitting to one family's blind spots), while bootstrapping local standing orders from `local/consolidation/state.json` keeps host-specific model lineups out of the public repository and resilient to context compaction.
- **Reopen when:** Packet maintenance overhead outweighs critique quality, or the owner changes the autonomous upgrade authority.

## Pending Owner Confirmation: D1, Canonical Auto-Review Signature

- **Status:** Pending owner confirmation.
- **Owner:** [`.agents/skills/review-code-change/references/posting.md`](../.agents/skills/review-code-change/references/posting.md)
- **Reason:** Recent reviews drifted across six signature variants; one consistent format distinguishes unvetted machine findings from personal architecture calls.
- **Reopen when:** The owner selects a different fixed signature string or chooses to omit model attribution.

## Pending Owner Confirmation: D2, Model Families For Open-Ended Review Lanes

- **Status:** Pending owner confirmation.
- **Recommended default:** Defer model selection to the owner's global model-routing policy without duplicating a model table inside this workshop, and honor any model restriction stated in the request.
- **Reason:** Keeping model policy in one place prevents drift when catalog versions change.
- **Reopen when:** A specific workbench shows a reproducible recall or precision gap tied to one model family.

## Pending Owner Confirmation: D3, Linear Pull Request Stack Mode

- **Status:** Pending owner confirmation (shipped default in `review-code-change`).
- **Owner:** [`.agents/skills/review-code-change/references/git-and-platform.md`](../.agents/skills/review-code-change/references/git-and-platform.md)
- **Reason:** Reviews routinely inspect multi-PR stacks, and an in-skill layer-by-layer mode avoids duplicating intake, verification, and schema machinery.
- **Reopen when:** Non-linear PR graphs or cross-repository stack orchestration require a dedicated multi-PR workflow.

## Pending Owner Confirmation: D5, Consolidation Cadence

- **Status:** Pending owner confirmation.
- **Owner:** [`methods/consolidation.md`](../methods/consolidation.md)
- **Reason:** Daily review usage benefits from fast feedback on comment outcomes and owner corrections, while the five-consecutive-idle-skip switch to weekly avoids empty runs during quiet periods.
- **Reopen when:** Review volume drops permanently to occasional use or the owner requests a manual cadence switch.
