# Git And Platform Intake

## Local Facts And Freshness Guards

Resolve exact objects. Do not substitute stale local branch tips for platform OIDs, and never run `git fetch` inside the user's checkout. Perform any remote fetch into named refs inside a disposable snapshot clone under `review-work/`:

```sh
git -C "$snapshot_clone" fetch origin \
  "+refs/heads/$base_ref_name:refs/remotes/origin/$base_ref_name" \
  "+refs/pull/$pr_number/head:refs/review/pr-head"
gh pr view "$pr_number" --json number,state,headRefOid,baseRefOid,baseRefName,mergeCommit,isDraft,title,body,statusCheckRollup > "$review_dir/platform-facts.json"
python3 .agents/skills/review-code-change/scripts/capture_review_snapshot.py \
  --repo "$snapshot_clone" --base "origin/$base_ref_name" --head refs/review/pr-head \
  --platform-facts "$review_dir/platform-facts.json" \
  --pr-body-output "$review_dir/pr-body.md" \
  --output "$review_dir/review-snapshot.json"
```

`capture_review_snapshot.py` stays strictly read-only (`GIT_OPTIONAL_LOCKS=0`). With `--platform-facts`, it requires live `headRefOid`, `baseRefOid`, and `state`; verifies that local head matches `headRefOid` and that resolved `--base` includes `baseRefOid` (catching stale local bases while allowing live `origin/<base>` tips that advanced past the PR's last sync); records `base_commits_since_merge_base`, `pr_title`, `pr_body_present` / `pr_body_length` (writing raw body text once to `--pr-body-output`), and normalized `status_checks` rollup counts (including `unsettled_names` for pending, running, or cancelled checks); and refuses an already-merged PR unless `--allow-merged` is passed. Add `--user-checkout "$user_checkout"` only when a local user checkout exists and `--repo` is a snapshot clone, so user-checkout status is tracked separately.

More than one best merge base blocks an exact single-range claim unless the platform provides an authoritative resolution.

Use three-dot pull request semantics: diff the merge base against the head. Keep the platform view for commentable lines and the local view for complete inventory, history, renames, copies, submodules, and execution.

Reconcile platform and local inventories. Explain generated-file hiding, file-count limits, binaries, submodules, rename thresholds, and stale snapshots.

## Pull Request Snapshot

Record:

- repository and pull request identity;
- base and head refs and exact OIDs;
- commits, changed files, checks, draft state, and mergeability;
- issue comments, review bodies, inline comments, every review thread and reply, resolved state, and outdated state;
- platform changed-line anchors;
- description and linked requirements as non-authoritative intent claims.

Paginate every collection. If the platform adapter cannot retrieve a discussion surface or complete changed-file inventory, record the gap.

## Anchors

Use the current head SHA. Use `RIGHT` for additions and context on the new file and `LEFT` for deletions. Use line and side fields, not deprecated diff positions.

Immediately before output or posting, refetch live platform facts and named refs into the snapshot clone and run the freshness comparison against the frozen snapshot:

```sh
git -C "$snapshot_clone" fetch origin \
  "+refs/heads/$base_ref_name:refs/remotes/origin/$base_ref_name" \
  "+refs/pull/$pr_number/head:refs/review/pr-head"
gh pr view "$pr_number" --json number,state,headRefOid,baseRefOid,baseRefName,mergeCommit,isDraft,title,body,statusCheckRollup > "$review_dir/platform-facts-live.json"
python3 .agents/skills/review-code-change/scripts/capture_review_snapshot.py \
  --repo "$snapshot_clone" --base "origin/$base_ref_name" --head refs/review/pr-head \
  --platform-facts "$review_dir/platform-facts-live.json" \
  --compare "$review_dir/review-snapshot.json"
```

A moved head, moved base tip, changed PR state, or changed user checkout exits non-zero and invalidates affected anchors and behavior evidence (pass `--user-checkout "$user_checkout"` on both calls when a local user checkout exists). If the PR merged mid-review, re-run with `--allow-merged`, keep `--head` at `refs/review/pr-head` (the PR's `headRefOid`), and set `--base` to the pre-merge base (`baseRefOid` or `<merge_commit>~1`). Never use the merge commit as `--head`: on a rebase merge, `<merge_commit>~1` is the PR's second-to-last commit, and against a lagging `baseRefOid` it pulls in unrelated base commits. Label any remaining findings as post-merge follow-ups rather than merge blockers.

## Working-Tree Changes

Record staged, unstaged, and untracked state separately, and state the untracked-file policy (keeping the user checkout read-only per [`authority-and-safety.md`](authority-and-safety.md#read-only-review)).

Resolve every read of a committed range through the object store, `git show <oid>:<path>`, not the file on disk. Someone may be editing the checkout while you review, including an agent already acting on your findings, and reading a modified file silently substitutes their work for the revision you froze.

## When The Change Moves

A long review outlives the branch. When the head advances, recompute the merge base rather than reusing the old one, capture a fresh snapshot, and reconcile the new inventory against the old. State the new base and head everywhere the old ones appeared, because stale anchors point at lines that have shifted.

Separate commits that arrived from the base branch from commits that belong to the change. A merge pulls other people's work into your diff; diffing against the recomputed merge base keeps it out. Name the merged work explicitly so no reviewer spends effort on it.

Commits that fix your own earlier findings are new unreviewed code in the areas you already judged riskiest, so review them as their own scope. For each fix, establish which of four it is: it closes the defect; it is present but wrong, so the defect survives while the code looks addressed; it is incomplete, closing one call site and missing a sibling; or it is correct but introduces a worse failure. Then ask whether a test now fails when the fix is reverted. "Correct and complete" is a real result worth recording.

## Linear Stack Layers

When reviewing a linear pull request stack (PR 1 -> PR 2 -> ... -> PR N):

- Review each layer against its live parent head OID, not against an unverified local branch or a sibling branch.
- After a parent layer squash-merges into the default branch, rebase the child layer onto live `origin/<base>` before reviewing it against `origin/<base>`, or until it is rebased inspect the two-dot interdiff `<old_parent_head_oid>..<child_head_oid>` so the already-merged parent changes are not re-attributed to the child.
- Keep one shared candidate ledger across the stack, with `pull_request` recorded on every output comment and suppression.
- Place each verified finding on the first layer that introduces the defect (first-failing-prefix placement), where the smallest complete fix belongs. When verification keeps a defect on a later layer, also check earlier layers in the stack for the same mechanism, because an earlier layer can merge alone.
- For non-linear PR graphs or independent multi-repository batches, review each PR or independent chain separately rather than flattening them into one diff.
