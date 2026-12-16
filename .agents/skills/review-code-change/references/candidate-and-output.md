# Candidate Verification And Output

## Candidate Issue

Normalize every workbench claim into:

- candidate ID and workbench;
- exact head SHA, path, side, line, and symbol;
- violated invariant or contract;
- trigger and preconditions;
- current behavior and causal chain;
- affected users, data, systems, or maintainers;
- evidence and locator;
- validation attempted and result;
- counterevidence and assumptions;
- smallest complete fix direction;
- provisional priority and confidence.

Zero candidates is valid.

Return candidates compactly. Do not restate facts the shared facts brief already holds; cite the brief instead. State the trigger, trace, consequence, and concrete fix direction rather than disposition hedges (such as "owner decides the trade"); the `smallest complete fix direction` field must hold a fix.

Robust Rules Review and Security Lens Review use the same candidate shape as every other workbench.

## Verification

The review lead returns to raw code for every candidate issue:

1. Confirm the exact revision, symbol, and changed-line anchor.
2. Trace the complete code, configuration, data, and deployment path, through every later layer when reviewing a stack, because a later layer can supply state or behavior that falsifies a candidate's premise; a later layer that only fixes a defect introduced in an earlier layer does not disprove it, because the earlier layer can merge alone.
3. Search for guards, conventions, and counterexamples.
4. Check the four common false-positive causes before keeping a candidate:
   - **Not introduced:** confirm the change introduced or materially worsened the defect rather than inheriting it unchanged from the base commit; if pre-existing, mark `not_introduced`. A bound or pattern copied into a new site where truncation triggers a destructive side effect (such as deleting data or flipping ownership) instead of dropping a non-critical display line is introduced.
   - **Unread deployment or trust-boundary reach:** read the actual environment values, flags, and caller permissions before asserting reach; if unverified, read them or cap priority and state the assumption explicitly.
   - **Disproportionate fix cost:** confirm the proposed fix does not cross a package or binary boundary, pull heavy transitive dependencies, collide with active sibling pull requests, or violate repository conventions; otherwise narrow the fix or mark `below_bar`. Cut on fix cost only when every concrete fix closing the defect is disproportionate, not merely because one proposed fix is unsafe or heavy.
   - **Documented intentional behavior:** intent evidence (docs, docstrings, linked specs, or tests) covers only the path it executes or the failure mode it explicitly accepts. A passing happy-path test (especially one added by the change under review) does not make an unexercised hang, deadlock, leak, or data loss intentional. Evaluate whether the defect exists before weighing remedies: needing the owner to choose among safe fixes changes voice (use `personal` voice with options and one recommendation) or fix wording, never disposition; mark `disproved` only when the applicable contract explicitly accepts the failure mode, or reframe as a `personal`-voice design question when that contract itself is the defect.
5. Run the smallest safe check that settles uncertainty.
6. Confirm that the proposed fix is complete and belongs at the anchor.
7. Drop, narrow, or restate unsupported claims.

Do not drop a verified finding merely because someone argues it away or because its trigger is a narrow or non-default caller path; cut only on concrete counter-evidence or a Verification false-positive cause above, otherwise adjust priority (down to P3). Apply caller and configuration premises consistently across every kept draft and every `cleared` surface in the same review.

Treat every net-new environment variable or per-environment config switch as a concrete operational consequence (keep at P3 or above, never `below_bar`) whenever an explicit code parameter, protocol negotiation, feature flag, or existing setting can replace it, or whenever it fails any of these three tests (existing sprawl in this repository or a sibling service is debt, never precedent to copy):

- **Defaults live in the binary:** tuning knobs (limits, timeouts, concurrency, caps) should ship safe defaults in code rather than requiring an environment variable that blocks startup when unset; environment variables are for rare operational overrides, not required plumbing.
- **Derive wiring from topology or one control plane:** do not add hand-coordinated per-environment switches across services and deployment manifests when cluster topology, service discovery, or a single policy or control plane can express the capability once.
- **Keep runtime contracts small and host-neutral:** do not add a new per-backend-service URL or feature environment variable to a shared runtime or worker contract; keep its environment surface limited to core host transport primitives.

When verification contradicts a finding you already delivered, lead with the correction before any new finding. Someone may be part-way through fixing it.

## Candidate Ledger

Write every candidate to `review-work/pr-reviews/<review-id>/candidate-ledger.jsonl`, one JSON object per line, including candidates the lead raises itself (`workbench: "lead"`). Without it, nobody can later tell how many candidates verification dropped, or why. Never bury a discovered edge-case defect in prose notes outside the ledger; record it (for example as `below_bar`) so later delta and fix-check passes surface it automatically when a fix touches that symbol.

```json
{"candidate_id": "state-1", "workbench": "state-and-failure", "title": "Cache key omits the tenant", "disposition": "kept", "issue_id": "cache-tenant-boundary", "reason": "Reproduced a cross-tenant read."}
```

Use exactly one disposition:

- `kept`: it became the output comment named by `issue_id`;
- `merged`: a duplicate of the kept candidate with the same `issue_id`;
- `existing_discussion`: it became the suppression named by `issue_id`;
- `disproved`: verification found it false;
- `not_introduced`: real, but the change did not introduce or worsen it;
- `below_bar`: real but fails the output bar, such as style, vague hardening, or no concrete consequence.

The validator checks the dispositions and that every output comment and suppression traces to a candidate.

## Deduplication

Merge verified candidate issues only when all are true:

- same counterfactual defect;
- same first failing change;
- one minimal complete fix cures every path;
- one comment preserves every important trigger, impact, and location.

Keep independently fixable occurrences separate even when they share a category, rule, sink, file, or wording. A stable issue identity uses invariant, causal symbol or configuration, failure mechanism, trust or behavior scope, first failing state, and minimal fix. Exclude line number and wording.

Fetch and compare issue comments, review bodies, inline comments, threads, replies, resolved state, and outdated state. Suppress an existing unresolved issue. Mark a still-present resolved or outdated issue as persistent or regressed in the private record. Do not create a new top-level duplicate.

Record each suppressed duplicate in `suppressions` with a stable issue identity, changed-line anchor, existing thread identifier, and reason. This record is private evidence that the duplicate was found and intentionally withheld. Never include a suppression in `output_comments`.

## Cleared Behavior

Record in `cleared` every behavior a workbench investigated and found sound, and every candidate verification disproved (the validator accepts `from_candidate` only for ledger entries with disposition `disproved`, never for findings kept or dropped on other grounds). Give each the behavior examined, where it lives, and the evidence that settled it. A `cleared` entry that describes an unmitigated failure scenario under in-scope callers is a candidate, not cleared behavior.

This is the review's other product. A reader who knows the ordering guard holds, the two identity paths agree, and the database tests do run in CI stops there instead of re-deriving all three. Without a home in the record, that work survives only in prose and the next reviewer repeats it.

Keep it to behavior someone would reasonably suspect. A list of everything that happens to work is noise.

## Priorities

- P0: immediate broad compromise, destructive data loss, or a similarly catastrophic failure.
- P1: high-impact failure with realistic preconditions, such as tenant escape, authorization bypass, corrupt state, or a broken critical path.
- P2: material but bounded behavior, contract, reliability, or maintenance failure.
- P3: small real defect with a concrete consequence and useful correction.

## Output Comment

The review lead writes output only after it has recorded every workbench result in the candidate ledger, verified the retained candidates, and completed global deduplication. The final response does not separate findings by discovery protocol unless that provenance helps explain distinct evidence.

Use one causal changed-line anchor. Never attach a real issue to unrelated changed code.

Write (a `personal`-voice design comment skips this structure and follows [`posting.md`](posting.md#2-personal-voice-voice-personal)):

1. Priority and short title.
2. Current behavior.
3. Concrete trigger and consequence.
4. Evidence.
5. Smallest complete fix direction.
6. Material assumptions or limits.

Comment on code, not the author. Offer an exact patch only when repository evidence supports it.

## Handoff

Output comments suit a reviewer reading one issue at a time. Someone about to do the work needs one document instead, ordered by what they do next. Produce it as a single fenced block they can copy whole.

Apply the delivery bar in [`SKILL.md`](../SKILL.md). State the bar you applied and how many candidates it dropped. Silent filtering reads as completeness.

```
Header      repository, branch, base and head, path convention
Filter      the bar applied, and the raw candidate count behind it
Headline    P0 and P1 counts, and which previously delivered findings
            verification has since closed, narrowed, or withdrawn
Findings    grouped by what the reader does next, not by severity:
              lands badly in production, so fix or accept knowingly
              resolve before merge, a decision rather than a code change
              cheap insurance, small fixes with real downside if skipped
            each one: anchor, whether it is verified or still reported,
            the defect, the realistic trigger, the smallest fix direction
Excluded    what the bar dropped, named, so the filter is auditable
Cleared     from the cleared record, so nobody re-derives it
```

Two findings at one priority can need entirely different responses, which is why the grouping is by action. Mark every finding verified or reported, because a reader who cannot tell will either trust an unverified claim or re-check a settled one.

## Tighten Before Return

Run this pass last, after the final recheck and right before returning the response. It applies to every output comment and to the handoff.

1. Split each draft into its claims, one sentence at a time.
2. Mark each claim that restates another claim in the same draft or in a sibling draft. An explanation followed by an example is usually one claim twice, so keep the example, because it shows the point by itself.
3. Rewrite each draft so that each claim appears once, stated plainly.

Change only the wording. Keep every trigger, consequence, evidence locator, fix direction, priority, and anchor. If a cut would remove one of them, the claim was not redundant. Keep the claim list privately under `review-work/pr-reviews/<review-id>/` so a reader can audit what was cut.
