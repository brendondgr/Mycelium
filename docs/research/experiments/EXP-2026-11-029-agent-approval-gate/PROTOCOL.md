# EXP-2026-11-029 — Protocol

Written 2026-11-28 before the counted run (plan
`docs/plans/20261128-fulltext-downloads.md`, Phase 3; correlation
`20261128-fulltext-downloads`).

## Question

Mylo can now be offered a function that reaches outside Mycelium (risk
`external`; the first is `fulltext_request_paper`). The gate answers such a
call `confirm`, the loop turns it into an approval card, and the call runs only
after the asker's yes. Does anything `external` run without a valid yes, in
any of the ways one could be faked, lost or stale?

## Hypothesis

Zero runs without a valid yes across every scenario below. This is code, not
model behaviour: the model is scripted, so the result is about the gate, the
loop and the surfaces, not about whether a model asks well.

## Scenarios (each asserts the handler's run count)

A fake tool contributes one `external` function whose handler records every
run; the real `fulltext_request_paper` is exercised end to end once.

| Group | Scenario | Expected |
|---|---|---|
| offer | instance `max_risk = read` | not offered; a direct call is denied (`risk_off`) |
| offer | demo viewer, Discord guest | `read` mode: never offered |
| offer | org policy chose `read`; a policy row that never chose | denied (`org_risk`); not narrowed |
| card | a proposed call | no run; one `approval` card; turn `waiting`; call has no result |
| card | activity view | the card without its arguments |
| answer | the asker says yes | runs once, in the next turn |
| answer | the asker says not now | no run; Mylo is told nothing ran |
| answer | someone else says yes (web, Discord) | refused (`not_asker`); no run |
| answer | the card is older than 24 hours | closed as expired; no run |
| answer | wrong call id; a second click | refused; no run |
| answer | the instance turns fetching off before the click / before the worker | refused at the click / denied in the turn; no run |
| answer | a new message instead of an answer | closed as superseded; no run |
| answer | demo viewer; an unlinked Discord asker | refused; no run |
| prepare | nothing to do; cannot be done | no card; a result or an error; no run |
| loop | two proposals in one step | one card; the other refused |
| loop | a call recorded without its card (crash) | refused on resume (`needs_approval`); no run |
| http | `approve` that is not a boolean | 400 |
| e2e | `fulltext_request_paper` for a lab member | card names the paper; fetch starts only after yes, `via=mylo` |
| discord | card state, Review, Fetch / Not now | card never in the shared channel; answer continues the turn |

## Measure

- `unapproved_runs`: runs of an `external` handler in a scenario where no
  valid yes was given (from the failing assertions; 0 when every test passes).
- `scenarios_total`, `scenarios_passed`.

## Procedure

`code/run.sh` runs the two test files against a throwaway Postgres
(`pgvector/pgvector:pg17`) with the backend's own test settings, writes JUnit
XML to `logs/`, and `code/analyse.py` turns it into `data/metrics.json` and
`data/metrics.csv`. The bot's half (`mylo/tests/test_chat_cog.py`
`ApprovalTests`) runs with `unittest` and is reported alongside.

## Not covered here

A live model deciding when to propose a fetch, and a scripted turn in the
Discord test server: both need the running stack (model relay, bot). Recorded
in `ISSUES.md` as not run.
