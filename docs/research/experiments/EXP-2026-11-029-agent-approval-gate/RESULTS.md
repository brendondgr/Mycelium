# EXP-2026-11-029 — Results

## 1. Headline

All 28 approval scenarios passed: no `external` function ran without a
valid yes (0 unapproved runs), and the bot's Fetch / Not now buttons passed
7 of 7. The hypothesis (C-061) survived, for the code with a scripted model.

## 2. Results table

Generated, not typed. Mean ± std across seeds; a single run is reported as
`n=1`, never as if it were a mean.

<!-- BEGIN GENERATED TABLE -->
| Measure | Value |
|---|---|
| scenarios_total | 28 |
| scenarios_passed | 28 |
| scenarios_failed | 0 |
| scenarios_skipped | 0 |
| unapproved_runs_upper_bound | 0 |
| bot_tests_total | 7 |
| bot_tests_passed | 7 |
<!-- END GENERATED TABLE -->

Per scenario: `data/metrics.csv` (n=1 run; the tests are deterministic).

## 3. Figures

None: a pass/fail table needs no figure.

## 4. Interpretation

C-061 holds as a property of the code: the gate answers `confirm` for an
`external` function in `ask` mode, the loop never runs a `confirm`, and the only
way to run one is an `approval_reply` written by `service.approve` after it
checked the asker, the expiry and the gate again (and the worker decides every
layer once more). It extends the access-gate line (C-031, C-037, C-058): rules
held in code rather than in the prompt, now for actions as well as reads.

## 5. Threats to validity

- Written and run by the agent that built the feature: the scenarios are the
  ones it thought of. A second reader or a fuzzer over event orders would be
  stronger.
- The model is scripted, so nothing here says whether a live model proposes a
  fetch at the right moment, asks too often, or claims a fetch it never got.
- One fake `external` function plus one real one; a future function with its
  own `prepare` step could settle things wrongly without breaking these tests.
- The Discord half is tested against fakes (no gateway): a real ephemeral
  message, and its 15-minute interaction token, were not exercised.

## 6. What surprised us

Nothing in the numbers. Building it showed that an org policy row created for
another reason (a Discord guest level) would have stored `max_risk = read` and
silently kept that lab from ever being offered a fetch; the migration makes an
unchosen policy `""` (narrows nothing) instead.

## 7. Follow-ups

- A live-model run: given a paper that is not stored, does Mylo propose the
  fetch when the abstract cannot answer, and not otherwise (needs the stack and
  the model relay). Copied to `../../OPEN_QUESTIONS.md` as Q-106.

## 8. Reproduction

```bash
docker run -d --rm --name p3-pg -e POSTGRES_PASSWORD=pw -e POSTGRES_USER=mycelium \
  -e POSTGRES_DB=mycelium -p 5433:5432 pgvector/pgvector:pg17
DATABASE_URL=postgres://mycelium:pw@127.0.0.1:5433/mycelium PUBLIC_HOSTNAME= \
  DJANGO_SECRET_KEY=local-test-key \
  docs/research/experiments/EXP-2026-11-029-agent-approval-gate/code/run.sh
```
