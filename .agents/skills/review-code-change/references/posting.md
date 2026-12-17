# Posting Voices, Gates, And Write-Back

Read [Voices And Approval](#voices-and-approval) when drafting or gut-checking a comment's voice. Apply the rest only when posting, approving, or otherwise writing to a host platform has been separately authorized by the owner (see [`authority-and-safety.md`](authority-and-safety.md)).

## Voices And Approval

Choose one delivery mode per item based on whether the owner has vetted the judgment call:

### 1. Auto Voice (`voice: "auto"`)

Use for machine-verified defects the owner has not personally rewritten: concrete bugs, broken contracts, failing or missing tests, state/concurrency races, and security flaws backed by evidence.

- Submit as one non-blocking `COMMENT` review per pull request. Never submit `REQUEST_CHANGES` for automated findings.
- End every inline comment body with one canonical signature line:
  `> Auto review by <model display name>`
  Use the catalog display name of the model that produced the finding.
- Keep the top-level review body empty or one short plain line. Never pair "non-blocking" with "before merge" or "blocking" in the same wrapper.

### 2. Personal Voice (`voice: "personal"`)

Use for architecture, contract, schema, migration, authorization-model, or one-way-door calls the owner will stand behind and defend: adding a new table when an existing model fits, introducing a new environment variable, changing public contract or migration semantics, or questioning feature scope.

- Write plain prose with **no severity tag** (`[P1]`, `**P1:**`) and **no signature footer**.
- Keep it short, the way the owner would ask a teammate: one point in three sentences or fewer, plain words before identifiers, and no line-number citations or step-by-step mechanism, because the anchor already shows the code. Name who acts and the exact state instead of paraphrasing them.
- End with one recommended direction, not a choice between two fixes, because picking the direction is the reviewer's job. Ask a direct question only for intent or a decision the author owns, after settling what the code, configuration, or connected repositories can show.
- Hold personal-voice drafts for the owner to workshop one at a time, after sending any agreed `auto` comments.

### 3. Approval

Use only on a clean pull request (no open blocking findings from this review unless the owner explicitly authorizes approving to unblock a stack) after explicit owner confirmation.

- Leave the approval body empty or one plain line.
- Never attach a signature footer to an approval.

## Pre-Posting Gates

Run all four gates immediately before any platform write:

1. **Explicit authorization:** confirm separate user authorization for this exact post or approval and record `external_posting_authorized: true` in `review-result.json`.
2. **Freshness check:** run the live refetch and `--compare` guard from [`git-and-platform.md`](git-and-platform.md#anchors). If the head moved, re-anchor or drop affected comments before posting.
3. **Merged mid-review:** if the pull request merged before posting, stop and follow the `--allow-merged` procedure in [`git-and-platform.md`](git-and-platform.md#anchors) (keeping `--head` at `headRefOid`, posting only high-value follow-ups, and labeling them explicitly as post-merge follow-ups).
4. **Draft lint and result validation:** run `python3 .agents/skills/review-code-change/scripts/check_draft_comments.py review-work/pr-reviews/<review-id>/review-result.json` (passing `--posting-plan <path>` when using a posting plan) and the result validator from [Return](../SKILL.md#return) on the same result, and fix every reported error before posting.

## Write-Back And Owner Edits

- **Write back every change:** whenever a gut check, re-verification, or owner edit or skip changes a comment's priority, voice, body, or keep/drop decision, update `review-result.json` and `candidate-ledger.jsonl` (with the reason) before posting, and set `delivery_state: posted` once the posts land, so local artifacts match what was posted.
- **Plan count integrity:** when presenting or executing a posting plan, verify the stated count equals the exact number of comments in the payload.
- **Owner edits are binding:** when the owner edits a draft, preserve their exact wording (fix clear typos only). Never add em or en dashes, mid-sentence hard wraps, rewrites, or tombstone sentences.
- **No unauthorized commitments:** never promise a pull request, follow-up fix, or external action to a third party.
