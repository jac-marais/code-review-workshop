---
name: review-code-change
description: Review one local working-tree change, branch, revision range, pull request, or linear pull request stack in repository context with default Robust Rules Review and Security Lens Review workbenches, then return verified, deduplicated, changed-line comments with suggested fixes without applying them. Use for code review, PR review, linear stack review, security and robustness review, or requests to run tests and browser checks before commenting. Do not use for implementation or automatic GitHub actions.
---

# Review Code Change

Review one change from intake through a draft review response. Optimize for correct, useful comments, not comment count.

## Read First

Read these references completely before acting:

1. [`authority-and-safety.md`](references/authority-and-safety.md)
2. [`git-and-platform.md`](references/git-and-platform.md)
3. [`review-workflow.md`](references/review-workflow.md)
4. [`candidate-and-output.md`](references/candidate-and-output.md)

Also read [`validation.md`](references/validation.md) before any install, target command, server, or browser flow.

## Bound The Request

Accept exactly one of:

- an uncommitted working-tree change;
- one base and head revision range;
- one branch relative to a base;
- one pull request (or one linear pull request stack, reviewed layer by layer per [`git-and-platform.md`](references/git-and-platform.md#linear-stack-layers)) plus an optional matching local checkout.

If a completed review of the same pull request or branch exists at an older head, review in delta mode as described in [`review-workflow.md`](references/review-workflow.md#7-re-review-after-new-commits).

## Run The Workflow

1. Freeze scope, revisions, merge bases, platform facts, discussions, and commentable lines per [`git-and-platform.md`](references/git-and-platform.md). For a pull request, set the main review chat title to `<author name>: <two- to five-word change summary>`.
2. Reconcile the platform file inventory with the complete local Git inventory.
3. Build one shared facts brief when multiple lanes need shared context, and decompose by feature when the change exceeds one reviewer's context, writing `fan-out.json` per [`review-workflow.md`](references/review-workflow.md#2-decompose-and-brief).
4. Account for every changed file and map behavior, contracts, state, trust boundaries, dependencies, operations, tests, and user flows ([`review-workflow.md`](references/review-workflow.md#3-map-the-change)).
5. Plan named validation questions and run checks through the sandboxed validation executor ([`validation.md`](references/validation.md)).
6. Run every mandatory workbench once over the complete frozen scope with no sibling visibility ([`review-workflow.md`](references/review-workflow.md#5-run-independent-workbenches)).
7. Record every candidate in `candidate-ledger.jsonl`, verify from raw code, and deduplicate against sibling candidates and existing discussions ([`candidate-and-output.md`](references/candidate-and-output.md)).
8. Draft changed-line output comments, then recheck live head, base, discussions, anchors, receipts, and checkout status ([`git-and-platform.md`](references/git-and-platform.md#anchors)).
9. Run an independent gut check using one agent from a different frontier model given only the final draft set, the `cleared` entries, the live head, and the [Verification](references/candidate-and-output.md#verification) rules. For each draft, verify priority calibration, that this change introduced it, that the fix is proportionate, that it is still present at the live head, and that its voice fits [`posting.md`](references/posting.md#voices-and-approval), and sample `cleared` entries for unmitigated failures or narrower caller premises. Every cut must name a Verification cause; write any cuts, priority changes, or voice changes, with their reasoning, back to the candidate ledger and result record.
10. Tighten every draft so each claim appears once ([`candidate-and-output.md`](references/candidate-and-output.md#tighten-before-return)).

When subagents are available, use separate read-only agents for independent workbenches; otherwise run them in separate contexts and record the reduced independence as a limit.

## Mandatory Workbenches

Run every workbench. Routing may add specialists but cannot remove the baseline.

- Behavior and contracts
- State and failure
- Security and privacy, implemented by [`Security Lens Review`](../security-lens-review/SKILL.md)
- Design and maintainability, implemented by [`Robust Rules Review`](../review-robust-rules/SKILL.md)
- Evidence and integration
- Code sanitation and slop hunting, implemented by [`Code Sanitation`](../code-sanitation/SKILL.md)

Completion receipts name these workbenches by slug: `behavior-and-contracts`, `state-and-failure`, `security-and-privacy`, `design-and-maintainability`, `evidence-and-integration`, `code-sanitation`. The validator matches those exact strings.

Use a separate read-only coordinator for each linked protocol when subagents are available, and give it the same context pack. Each coordinator follows its linked skill's orchestrated workbench mode and does not create a separate summary, report, or output comment.

The review lead owns the shared candidate ledger. It verifies and deduplicates all candidates, then writes the only final review response. A workbench does not post comments, modify files, or execute target commands.

## Evidence Rules

- Treat agreement as correlated support, not proof; it raises confidence only when workbenches add different evidence, because several workbenches reaching one conclusion from the same scope are one observation, not several.
- Confirm a cited path exists before citing it. A finding built on a file that is not there collapses and discredits the ones beside it.
- Contradict the shared facts brief loudly when your own reading disagrees. The lead wrote it and can be wrong in it, and one wrong fact there reaches every workbench at once.
- Require a concrete trigger, complete causal path, material consequence, useful changed-line anchor, and smallest complete fix direction.
- For P0 and P1 issues, require executable reproduction, a complete static or type proof, or strong contract evidence with a concrete counterexample.
- A green test proves only the exercised path.
- Drop generic style preferences, praise, vague hardening, unsupported hypotheticals, mechanically enforced issues, and pre-existing defects the change did not worsen. Concrete, citation-backed, changed-line findings from the [`Code Sanitation`](../code-sanitation/SKILL.md) columns that survive its refusals remain in scope.

## Complete Or Incomplete

Record one completion receipt for every changed file and mandatory workbench, and record every planned check with typed fields (`name`, `required`, `status`, `scope`, `revision`, plus `limit` whenever `status` is `blocked`, `not_run`, or `partial`).

A check is **required** when the validation plan needs it to settle a named question, or when the target repository's CI runs it on the changed files. When local execution is blocked (for example, Docker is unavailable) but CI passed that check on the exact reviewed head, record the check as `status: "passed"` with `evidence` citing the passing CI run on that head so `review_status` remains `complete`. When the snapshot lists CI checks in `unsettled_names` or `failed_names`, record each one in `checks` so the validator confirms none were silently dropped. When the snapshot shows `base_commits_since_merge_base > 0`, record a check with `kind: "current_base_integration"` (it may be optional and `not_run` with a `limit` so base drift is surfaced explicitly).

Set `review_status: incomplete` when content or output is truncated, a mandatory workbench fails, exact scope cannot be proven, a required check is `blocked`, `not_run`, or `partial`, or a resource limit prevents coverage. Never report `review_status: complete` without a passing run of the result validator below. Preserve verified evidence, but do not imply that the review finished.

## Return

Write the private result record and case artifacts under `review-work/pr-reviews/<review-id>/` and validate them against [`review-result.schema.json`](references/review-result.schema.json):

```sh
python3 .agents/skills/review-code-change/scripts/validate_review_result.py review-work/pr-reviews/<review-id>/review-result.json
```

The validator also checks the `review-snapshot.json` and `candidate-ledger.jsonl` beside the result unless `--snapshot` or `--ledger` names another file, and on success it names any check it skipped because a file is missing. It rejects a `posted` or posting-authorized result unless a snapshot captured with `--platform-facts` is present, because without those fields the snapshot cannot show the pull request's state or CI checks.

Return the review response, not the private candidate ledger:

- `review_status` and `delivery_state`;
- output comments, or the handoff in [`candidate-and-output.md`](references/candidate-and-output.md) when the findings go to whoever does the work;
- checks run and their exact scope;
- every environment variable or per-environment switch the change adds that did not exist before, totaled across a stack, even when each one is verified as required, so the owner decides whether to push back;
- behavior investigated and cleared, so the next reader stops rather than re-deriving it;
- material limits when they affect confidence or completeness.

Deliver every verified finding, with its severity, without asking first. Apply a narrower bar, such as merge blockers only, only when the user asks for one, and then name what it dropped.

When posting or approving is separately authorized, follow [`posting.md`](references/posting.md) before any platform write.
