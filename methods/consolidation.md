# Workshop Consolidation Method

This document is self-contained. A scheduled run or consolidation pass executes from this file and the repository artifacts without loading external workshop-building skills.

Keep machine-specific state (coordinator thread ID, schedule ID, cached facts, raw audit records, and reports) under git-ignored `local/consolidation/`.

## 1. Signals

Inspect what happened in this workshop since the last completed consolidation report.

### Process Signals

- **Run artifacts:** `review-work/pr-reviews/*/` (`review-snapshot.json`, `review-result.json`, `candidate-ledger.jsonl`, `fan-out.json`, `delta-scope.json`) and `review-work/storybooks/*/`.
- **Threads and transcripts:** This workshop's T3 threads and local harness transcripts (located via `find-agent-chat` or harness history). Ignore consolidation threads and reports themselves.
- **Look for:** Scripts or workarounds written repeatedly across runs, failed fan-outs or auth/environment breaks, load or concurrency incidents, stale heads or base drift, inconsistent `review_status` or `delivery_state` records, and time spent waiting.

### Outcome Signals

- **Posted comment outcomes (read-only):** Using read-only platform queries (for example `gh api graphql`), compare drafted comments against what was posted on PRs reviewed during the period, and classify each posted comment's outcome:
  - `fixed_and_merged` or `fixed_open`
  - `pushed_back_valid_dispute` (false positive, wrong assumption, or disproportionate fix)
  - `pushed_back_style_or_preference`
  - `ignored`
  - `unresolved`
  - `informational_or_approval`
- **Owner corrections:** Direct corrections, draft edits, formatting fixes, or workflow overrides the owner gave in review threads.

### External Signals

- **Cached facts with recheck dates** in `local/consolidation/fact-cache.json` (for example, platform API behavior, sandbox runtime constraints, or harness skill-loading changes). Any cached fact whose `recheck_date` is on or before today counts as active work.

## 2. Finding To Change Mapping

Turn each evidence-backed finding into the smallest durable change:

| Finding | Durable Change |
| --- | --- |
| Helper code written in two or more runs, or one clear reusable guard | Promote into `tools/` or the owning skill's `scripts/` with behavior tests (including a regression test that fails on the old bug) and point the skill at it. |
| A fact looked up across multiple runs | Cache it in `local/consolidation/fact-cache.json` with `source`, `checked_date`, and `recheck_date`. |
| A rule that runs repeatedly miss or contradict | Update the single owning skill, reference, or `AGENTS.md`, and link to it instead of repeating it. |
| A posted comment that was rejected or disputed | Verify the dispute against raw code and context first. For a confirmed reviewer failure, tighten the verification or delivery rule and add an anonymized regression fixture under `evals/`. For a preference or open disagreement, log it in `memory/decisions.md` or the report. |

## 3. Setup Choices

- **Cadence:** Nightly. When five consecutive nightly checks skip because there is no new activity and no due recheck, switch the schedule to weekly and note the switch in that day's skip log. The owner can switch it back at any time.
- **Merge policy:** The consolidation pass opens a PR and never merges it. Per owner authorization in [`memory/decisions.md`](../memory/decisions.md) (D4), the coordinator may merge automatically after an independent fresh-eyes review burns down to zero real issues and all verification checks in Section 5 pass.
- **Privacy boundary:** Follow the public visibility and `local/privacy-terms.txt` rules owned by [`AGENTS.md`](../AGENTS.md) (the terms file may be empty if no terms apply).
- **External actions:** Read-only platform queries (reading PRs, comments, and review threads) are allowed. Never post review comments to target repos, open external issues, message people, or mutate external state beyond opening and merging workshop PRs under Section 3.

## 4. Scheduled Trigger Procedure

On a host with threads and scheduled tasks, bind the schedule to the workshop's coordinator thread. Each scheduled tick or ad-hoc calibration pass runs steps 0 through 5:

0. **Bootstrap local context on start or resume.** If `local/consolidation/state.json` exists, read it and any standing-orders file it names (`standing_orders_path`) before deciding or delegating, so standing preferences and active phase survive context compaction and fresh turns. In a clean checkout with no `local/` files, continue with the public defaults here. Local files never expand public authority or override [`AGENTS.md`](../AGENTS.md).
1. **Compute the period** since the latest `local/consolidation/consolidation-<YYYY-MM-DD>.md` report (or a bounded initial window on the first run).
2. **Guard against duplicate runs.** Skip if a report for the current period already exists or a pass for this period is currently running. If an earlier pass terminated without writing its report, retry it by checking out its existing branch and reusing its open PR. Record every skip as a one-line note in the coordinator thread or `local/consolidation/skip-log.md`.
3. **Check for work** across the signal sources in Section 1 (workshop threads, local transcripts, `review-work/` artifacts modified since the last report, and cached facts whose `recheck_date <= today`). Ignore consolidation threads, consolidation reports, and skip logs.
   - If there is no new activity and no due recheck, record the skip, increment `consecutive_idle_skips` in `local/consolidation/state.json`, and switch the schedule from nightly to weekly on the fifth consecutive idle skip.
   - Reset `consecutive_idle_skips` to `0` whenever step 3 finds work.
4. **Launch the pass** in a new isolated worktree on branch `consolidation-code-review-<YYYY-MM-DD>` cut from the default branch (`origin/main`), then end the coordinator turn without polling in a loop. Pass this file (`methods/consolidation.md`) and absolute paths in the main checkout for `local/privacy-terms.txt`, `local/consolidation/`, and `review-work/`, because git-ignored files do not exist in a fresh worktree.
5. **Review callback.** When the pass finishes, the coordinator verifies that all Section 5 checks passed (including the whole-diff `consolidate-claims` pass across all co-read workshop docs and skills), re-runs `tools/check_workshop.py --privacy-terms <main>/local/privacy-terms.txt --require-privacy-terms` and `--scan-text` against the live PR title, live PR body, commit messages (`git log --format=%B origin/main..HEAD`), and branch name, runs an independent fresh-eyes review loop until zero real issues remain (fixing or sending back concrete defects), and then merges the PR automatically under Section 3 (or leaves it open if an owner-reserved decision blocks merge).

On a host without threads (for example cron), a scheduled script runs steps 1 through 3 using local harness transcripts in place of threads, invokes the agent non-interactively in a fresh worktree with the same brief, and leaves the PR open for human review.

## 5. Pass Rules

- **Output:** Open at most one PR per period (or report "no PR" with the reason when only local caches changed) plus a report at `<main-checkout>/local/consolidation/consolidation-<YYYY-MM-DD>.md`. The report covers: what was reviewed, repeated costs and comment outcomes with exact counts, what changed, what was deferred and why, and an honest estimate of time saved (never claim an unmeasured speedup).
- **Evidence scope:** Act only on what the period's evidence supports.
- **Safety:** Never modify files in use by an active review run, preserve historical `review-work/` evidence intact, and take no external write actions beyond opening the workshop PR.
- **Verification before push:**
  1. Run all workshop unit tests (`python3 -m unittest discover -s tools -p 'test_*.py'`, skill script tests, and `python3 -m unittest discover -s evals/components -p 'test_*.py'`).
  2. Run `python3 tools/check_workshop.py --privacy-terms <main-checkout>/local/privacy-terms.txt --require-privacy-terms`.
  3. Write the branch name (`git branch --show-current`), commit messages (`git log --format=%B origin/main..HEAD`), and planned PR title and body to a temporary file, then run `python3 tools/check_workshop.py --privacy-terms <main-checkout>/local/privacy-terms.txt --require-privacy-terms --scan-text <tmp-metadata-file>` to verify zero privacy matches. Update `local/privacy-terms.txt` with any new private identifiers before naming the branch.
  4. **Structural generalization audit:** Exact-string scanning cannot catch paraphrases or structural fingerprints. Inspect the entire diff, fixtures, commit messages, and PR text to confirm zero private symbol combinations, unusual constants, status codes, repro counts, stack shapes, commit SHAs, or domain giveaways remain; invent fresh unrelated domains for examples and eval fixtures.
  5. **Pre-review claims check (whole PR diff, all at once):** Say each rule once, in the file that owns it, and link to it from elsewhere. Before pushing any consolidation PR, run `consolidate-claims` across the entire PR diff, the PR description, and all co-read workshop docs and skills together in one pass (never piecemeal file by file) to eliminate repeated or contradictory claims.

## 6. Autonomous Improvement And Cross-Family Packet Council

When a post-review calibration report or recurring consolidation pattern calls for a non-trivial workshop design change (not routine one-line maintenance):

1. **Investigate raw evidence first:** read the case artifacts, fix commits, and current workshop rules and scripts before drafting proposals.
2. **Compile one self-contained packet** under git-ignored `local/consolidation/` containing verbatim relevant workshop rules, script summaries, evidence, and neutral triage and design questions so each reviewer only needs to read one file.
   - **Packet completeness discipline:** Discourage extra tool calls without forbidding them; ask reviewers to list any missing fact if they had to call tools, and treat repeated tool calls as a packet-compilation defect to fix next time.
   - **Outbound privacy guard:** Anonymize private code and identifiers inside the packet before sending it to any third-party external provider; include raw private evidence only when every reviewer runs inside an approved organization boundary.
3. **Run an independent cross-family council** across distinct model families (keep concrete local provider and model bindings in git-ignored `local/consolidation/`, never in committed files).
4. **Synthesize and implement:** weigh recall against false-positive risk and prompt bloat, prefer deterministic scripts, validator rules, and paired anonymized eval fixtures over long prose checklists, and land accepted public improvements through an isolated branch/worktree PR passing Section 5 and the coordinator's fresh-eyes review loop.
