# Code Review Workshop

A harness-neutral workshop for reviewing local code changes, single pull requests, and linear pull request stacks. It returns a small set of verified, deduplicated, GitHub-ready comments with suggested fixes and never applies them.

## Current Status

- Research maturity: `surveyed`, with the first workbench dependencies `distilled`.
- Product maturity: `bounded`.
- Review skills are repo-local.

## Operable Success

A fresh agent receives this request:

> Review PR `<number>` in the supplied local repository. Run the checks needed to verify the change. Do not modify the repository. Return only verified, deduplicated inline comments with suggested fixes.

The agent inspects the change in repository context, runs useful checks in an enforced sandbox, uses independent workbenches, verifies each candidate issue, removes duplicates, anchors each verified issue to a changed line, and returns comments that a maintainer can post without rewriting.

## Start Here

1. Read [`AGENTS.md`](AGENTS.md) for workshop bounds, authority, visibility, private directories (`local/` and `review-work/`), and routing.
2. Read [`memory/decisions.md`](memory/decisions.md) for architectural rationale and pending owner calls.
3. Use [`library/source-map.md`](library/source-map.md), [`library/glossary.md`](library/glossary.md), and [`library/source-use-policy.md`](library/source-use-policy.md) for distilled domain knowledge.

## Workflows

| Workflow | Purpose |
| --- | --- |
| [Automatic review](.agents/skills/review-code-change/SKILL.md) | Review one local change, pull request, or linear stack and return verified, deduplicated comments. |
| [Guided human review](.agents/skills/pr-storybook/SKILL.md) | Help a human understand and inspect one large change through a guided HTML review. |
| [Robustness review](.agents/skills/review-robust-rules/SKILL.md) | Evaluate a change against the Rules for Robust Software. |
| [Security lens review](.agents/skills/security-lens-review/SKILL.md) | Run a multi-lens security review of a change or codebase. |
| [Code sanitation audit](.agents/skills/code-sanitation/SKILL.md) | Hunt AI code slop across five inspection columns so a change earns a Spotless report. |
| [Workshop consolidation](methods/consolidation.md) | Audit recent reviews and comment outcomes to ship small durable workshop improvements. |

## Verification And Evals

- Integrity, links, and local privacy scan: `python3 tools/check_workshop.py`
- Script and schema unit tests: `python3 -m unittest discover -s tools -p 'test_*.py'` and `python3 -m unittest discover -s .agents/skills/review-code-change/scripts -p 'test_*.py'`
- Lightweight component evals: [`evals/components/README.md`](evals/components/README.md)

## License

This project is available under the [MIT License](LICENSE). See [Third-Party Notices](THIRD_PARTY_NOTICES.md) for attributed material distributed under another license.
