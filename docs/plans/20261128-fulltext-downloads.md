# Full-text downloads — plan

**Status:** proposed 2026-11-28, not started. Decisions D-1 to D-4 below wait on
the owner.
**Correlation ID:** `20261128-fulltext-downloads`
**Owner:** Brendon (product direction). This is a working document: delete it
when the work ships and record the outcome in `docs/changelog.md`.

## Objective

Let a person get a paper's full text from the app and from Mylo: see whether a
copy can be had, ask for it, follow the request, read it, and download the
original. Build it on `tools/fulltext`, which already fetches and stores papers
but has no API or app surface (its README: "an API comes later"). The public
demo never lets a visitor fetch or download a paper.

## What exists

**In Mycelium (`tools/fulltext`, shipped 2026-11-08/09).**

| Piece | Where |
|---|---|
| The engine (identifiers, resolver incl. arXiv + DataCite, routing, fetchers, PDF/JATS/HTML → markdown, switch-offs, cache) | `tools/fulltext/engine/` |
| Stored papers, requests (with `batch`, `explanation`, `retryable`, `next_steps`), per-source verdicts | `models.py`: `FulltextDocument` (`licensed`, `original_path`, `markdown_path`), `FulltextRequest`, `SourceVerdict` |
| The write door: `check` (fetches nothing), `request` (inline or Celery), `retry`, `sources` | `service.py`, `tasks.py:run_requests` |
| The read door: `document`, `availability`, `request_state` | `read.py` |
| Mylo, read only: `fulltext_availability`, `fulltext_read_paper`, `fulltext_search_paper`; licensed text shown no wider than a lab | `agent.py`, skill `tools/agent/skills/paper-question` |
| Shell | `manage.py fulltext_get`, `manage.py fulltext_sources [--check]` |
| Publisher keys (instance-wide secrets, `.env` only) | `ELSEVIER_API_KEY`, `ELSEVIER_INST_TOKEN`, `SPRINGER_API_KEY`, `WILEY_TDM_TOKEN`, `CORE_API_KEY`, contact `FULLTEXT_CONTACT_EMAIL` |

**In PubMedExtraction (`/home/bdgr/Tools/PubMedExtraction`, outside this
repo; last commit 2026-10-29).** The engine was ported from it on 2026-11-08,
so its fetching code is not new here. What Mycelium does not have is its
**FastAPI service** (`server/app.py`, `jobs.py`, `help.py`):

- an agent-readable help tree (`/api/help`, `/api/help/{identifiers,statuses,sources,layout,jobs}`) that explains how to send identifiers and read every status;
- `POST /api/resolve` (verify and route, fetch nothing);
- `POST/GET /api/fulltext` (up to a small limit, wait, text inline);
- bulk jobs: `POST /api/jobs`, status, results by status, a per-job README of what came back and why not, one paper as markdown, retry the failures, cancel;
- `save_abstract_only` for papers with no full text.

We take the **endpoint shape and the help text**, not the service. It keeps
jobs in memory and folders, authenticates with one bearer token, and has no
notion of users, labs or licences. In Mycelium, Django owns auth, permissions
and audit, Postgres holds the requests (`FulltextRequest` already does what
`job.json`/`results.json` do), and Celery runs the queue.

**Keys.** `ops/fulltext/import_keys.py` copies the full-text keys from
another project's `.env` into Mycelium's without printing them (dry run by
default; `--apply` writes; keys already set are kept unless `--overwrite`).

## Decisions for the owner

- **D-1 Who may download a subscription copy.** A paper fetched with the
  instance's Elsevier / Springer / Wiley access (`licensed=True`) came through
  the institution's licence. *Proposed:* the original file (the PDF) and the
  full markdown go only to accounts verified at the instance's institution(s),
  and every such download is audited. Open-access copies go to any signed-in,
  verified account. Mylo's existing rule (licensed text no wider than a lab)
  stays.
- **D-2 How Mylo fetches.** Mylo loads only `read` functions today
  (`LOADABLE_RISKS = ("read",)` in `tools/agent/registry.py`; the agent plan
  deliberately left out approval cards). Fetching spends the instance's
  publisher quota and calls outside services, so it is `external` risk.
  *Option A (proposed for this plan):* Mylo checks availability and answers
  with a **Get full text** action on the paper; the person clicks it, and it
  calls the same API as the app button. No change to the agent's risk model.
  *Option B (later):* a real `fulltext_request_paper` function at `external`
  risk, confirmed through the existing `ask_user` pause, which means opening
  `LOADABLE_RISKS` and the four risk steps of the permission ladder
  (`tools/agent/permissions.py`) for the first time. It needs its own gate
  test before it ships.
- **D-3 Limits.** *Proposed:* new `[tools.fulltext]` settings
  `requests_per_person_per_day` (default 25) and `requests_per_instance_per_day`
  (default unset), checked before anything is queued. With billing on, an
  entitlement feature `fulltext` read through `billing.entitlements`. Which
  tiers get it is the owner's call; with billing off (the default) everyone has
  it.
- **D-4 Mylo in the demo.** Downloading and fetching are refused in the demo
  (below). *Proposed:* Mylo in the demo may still read **open-access** papers
  that are already stored, to answer a question, but never licensed ones, and
  it is never offered the fetch action. The alternative is no full text for
  Mylo in the demo at all.

## The demo rule (non-negotiable)

The demo door (`web/backend/apps/demo/middleware.py`) refuses unsafe methods
but **passes every `GET`**, so a `GET …/file/` download route would get through
unless it is closed explicitly. Three layers:

1. **Server, route level:** add `"api/tools/fulltext"` to `ALWAYS_REFUSED` in
   the demo middleware, so every full-text route under `/api/demo/` answers
   `403 demo_read_only`, `GET` included.
2. **Server, function level:** every full-text view and agent handler also
   refuses a demo viewer (`apps.demo.world.is_demo_user`), so a route added
   later, or reached another way, is still refused. Mylo's handlers follow D-4.
3. **App:** the full-text control is not rendered under `/demo` (the
   `DemoProvider` context). This layer is cosmetic; layers 1 and 2 are the
   guarantee.

Tests: a demo request to each full-text route (including the file download)
is refused; the existing sweep over every URL pattern still passes; a Mylo turn
as the demo viewer offers no fetch action and cannot read a licensed paper.

## Phases

Each phase is built, tested and fixed by one agent before the next starts.

### Phase 0 — keys and a live check (operator, ~10 minutes)

```bash
python3 ops/fulltext/import_keys.py /home/bdgr/Tools/PubMedExtraction/.env
python3 ops/fulltext/import_keys.py /home/bdgr/Tools/PubMedExtraction/.env --apply
make restart
docker compose exec backend uv run --no-sync --directory web/backend python manage.py fulltext_sources --check
```

Done when `--check` lists each keyed source as `on`, or explains why not (for
example "key fine, not entitled from this network": Elsevier and Wiley grant
subscription content only to a subscribing network's IP address).

### Phase 1 — the API (backend, `tools/fulltext`)

New `tools/fulltext/views.py`, `urls.py`, `serializers.py`, `permissions.py`,
mounted at `/api/tools/fulltext/` (the tool README's API row changes from "—").
Every POST registers both slash forms.

| Route | Method | Does |
|---|---|---|
| `sources/` | GET | which sources this instance can use, and why not (`service.sources`) |
| `items/<content_id>/` | GET | what the button needs for one corpus paper: availability, the stored document if any, the latest request for it |
| `check/` | POST | `{content_ids}` or `{identifiers}` → availability per paper; fetches nothing (`service.check`) |
| `requests/` | POST | `{content_ids}` → 202 with queued requests (`service.request(..., background=True)`); limit-checked (D-3) |
| `requests/<uuid>/` | GET | status, `explanation`, `retryable`, `next_steps` |
| `requests/<uuid>/retry/` | POST | re-queue if retryable |
| `documents/<uuid>/` | GET | metadata, source, licence, size |
| `documents/<uuid>/markdown/` | GET | the markdown rendering |
| `documents/<uuid>/file/` | GET | the original (PDF/XML/HTML), `Content-Disposition: attachment`, served from `data/fulltext/`, licence-gated (D-1) |
| `help/`, `help/<topic>/` | GET | PubMedExtraction's help text, adapted: identifiers, statuses, sources (for Mylo and for API users) |

- **Permissions:** signed in and verified (`require_verified_email`); the
  corpus item must be one the person can see; licensed files per D-1; a person
  sees only their own requests, plus their labs' requests if D-1 allows.
- **Audit:** an `AuditEvent` for every request and every licensed download.
- **Paths:** the file view resolves the stored path under
  `config.data_root()` and refuses anything outside it.
- **Demo:** layers 1 and 2 above.
- **Docs:** `docs/api-contract.md`, `docs/repo-map.md`, `tools/fulltext/README.md`.

Validation: `ops/test-fast.sh tools/fulltext tools/_framework/tests web/backend/apps/demo`,
then `make test-fast`.

### Phase 2 — the app (frontend)

A **Full text** control in the opened item (`ItemDetail` in
`web/app/src/components/portal/feed/parts.tsx`) and a compact form on paper
cards (`FeedCard`), personal, lab and project feeds alike (they share the
component), plus the report entry where a paper is opened. States:

- checking;
- **stored**: Read (markdown in the reading pane) and Download original;
- **open** or **subscription**: Get full text;
- **fetching**: polls `requests/<id>/`, and the person may leave the page;
- **unavailable** or **failed**: the engine's reason in plain words, plus Retry when retryable;
- **limit reached**;
- **not allowed**: a licensed copy the person may not download (D-1).

Hidden in the demo. Keyboard, contrast, reduced motion and phone width per
`docs/skills/ui-frontend.md` and `mobile-friendly.md`.

Validation: `tsc --noEmit`, ESLint, and a browser check at `localhost:11050`
of each state on desktop and phone, plus `/demo` showing no control.

### Phase 3 — Mylo

- **New read functions** (no change to the risk model):
  `fulltext_sources` (what this instance can reach), `fulltext_request_status`
  (where a person's request stands), `fulltext_stored` (papers already
  stored for this person, lab or project, so "what have we got the full text
  of?" has an answer).
- **Fetching per D-2.** Under option A, the reply carries the Get full text
  action on the paper ref, rendered by the Mylo surfaces (web; Discord shows a
  link to the item). Update the `paper-question` skill: check availability, and
  if a copy can be had but is not stored, offer the action instead of answering
  from the abstract alone.
- Demo per D-4.

Validation: `tools/agent/tests`, `tools/_framework/tests` (exports,
platform-import ratchet, golden), and a scripted Mylo turn as a lab member and
as the demo viewer.

### Phase 4 — bulk (optional, after use shows a need)

"Get the full text of my saved papers / this slate": one `POST requests/`
with many items under one `batch` (the model already has it), a batch status
view, and PubMedExtraction's per-job "what came back and why not" summary as
an endpoint rather than a README file. Queued at a low priority so a single
person's click is never stuck behind a batch.

## What changes

- **New routes:** `/api/tools/fulltext/…` (Phase 1).
- **Config:** `[tools.fulltext] requests_per_person_per_day`,
  `requests_per_instance_per_day` (D-3), as `Setting`s in `tools/fulltext/tool.py`.
- **Entitlement:** `fulltext` if billing is on (D-3).
- **Demo:** `ALWAYS_REFUSED` gains `api/tools/fulltext`.
- **Agent:** three read functions; skill text; option B only if D-2 chooses it.
- **Docs:** `api-contract.md`, `repo-map.md`, tool README, `goals.md` (fulltext
  gets an app surface), changelog.

## Measuring it

EXP-2026-11-004 measured 0.54 full text on 200 live-corpus papers with **free
sources only**. Once Phase 0's keys are on, rerun the same 200 as an amendment
to that experiment (or a new one), recorded under `docs/research/experiments/`,
and say in the app's copy only what that measurement supports.

## Not in this plan

- Running PubMedExtraction's FastAPI service beside Mycelium, or a second job
  store.
- Users entering their own publisher keys (keys stay the instance's).
- MinIO or any object storage: files stay under `data/fulltext/`.
- Fetching papers ahead of time in the nightly run.
- Claim/stance, hypothesis, or deep-Q&A engines. They read through this tool
  later.
