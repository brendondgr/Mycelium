# EXP-2026-11-029 — Issues

- **Dirty tree at run time.** The change under test (the approval flow and the
  full-text functions for Mylo, fulltext plan Phase 3) was uncommitted when
  `code/run.sh` ran; `code.commit` names the parent `b0b5a7b`. The commit that
  adds this folder holds exactly the code that was run.
- **Not run: a live model, and the Discord test server.** The model endpoint
  is reached through the stack's relay, which was not running, and starting the
  full stack would also start its scheduled jobs (Discord outbox, reminders)
  against real people. Both are left for Q-106.
- **The bot's tests are counted from unittest's tail** (`logs/bot-tail.txt`),
  not per test; `analyse.py` reads "Ran N tests … OK".
