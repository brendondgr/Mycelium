# Full-text downloads — plan

**Status:** decisions D-1 to D-4 settled by the owner 2026-11-28. **Phases 1
(the API), 2 (the app) and 3 (Mylo asks before fetching) built 2026-11-28**;
Phases 0 (operator), 4 and 5 open. See "Phase 1 as built", "Phase 2 as built"
and "Phase 3 as built" below.
**Correlation ID:** `20261128-fulltext-downloads`
**Owner:** Brendon (product direction). This is a working document: delete it
when the work ships and record the outcome in `docs/changelog.md`.

## Objective

Let a person get a paper's full text from the app and from Mylo: see whether a
copy can be had, ask for it, follow the request, read it, and download the
original. Build it on `tools/fulltext`, which already fetches and stores papers
but has no API or app surface (its README: "an API comes later"). Mylo fetches
only after the person explicitly says yes, and the same ask-then-fetch path
lets Mylo read a grant's or fellowship's own page when the stored text is not
enough (Phase 5). The public demo never lets a visitor fetch or download a
paper.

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
| Mylo's confirmation design: modes `read` / `ask` / `trusted`, a `confirm` verdict, an `approval` event, a card on the web and ephemeral buttons in Discord, 24-hour expiry | **designed, not built**: `docs/plans/mylo-agent/permissions.md` § "Modes and confirmation"; `MODES` and the `confirm` verdict exist in `tools/agent/permissions.py`, but `LOADABLE_RISKS = ("read",)` in `tools/agent/registry.py` and nothing in the loop handles `confirm` yet |
| Grant call pages already fetched for enrichment (fetch and parse kept apart, raw pages on disk) | `tools/retrieval/collect/grants/enrich.py`, `collect/core/http.py` (`PoliteClient`), `collect/core/rawstore.py`, `collect/grants/normalize.py` (`html_to_text`); every item keeps `ContentItem.source_url` |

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

## Decisions (settled 2026-11-28)

- **D-1 Subscription copies go only to the subscribing institution.** A paper
  fetched with the instance's Elsevier / Springer / Wiley access
  (`licensed=True`) came through an institution's licence. Its original file
  and full markdown go only to accounts **verified at an institution listed in
  `[tools.fulltext] licensed_institutions`** (the verified affiliation from
  `apps/accounts/institution.py`, never a typed one). If the list is empty, no
  one downloads a licensed copy. Open-access copies go to any signed-in,
  verified account. Every licensed download and every refusal is audited.
  Mylo's existing rule (licensed text no wider than a lab) stays, and a
  licensed paper is read to someone only if they would also be allowed to
  download it.
- **D-2 Mylo asks, the person says yes, then Mylo fetches.** Fetching spends the
  instance's publisher quota and calls outside services, so it is `external`
  risk. Mylo never fetches on its own: it proposes the fetch, the person
  approves it explicitly, and only then does the request run. This is the
  first use of the confirmation flow the agent plan designed (`ask` mode,
  `confirm` verdict, `approval` event). Phase 3 builds it generally, so later
  functions that change things reuse it. The app button (Phase 2) stays as
  the way to get a paper without Mylo.
- **D-3 Limits are the institution's to set.** New `[limits]` keys, each
  `"unlimited"` or a number like every other limit:
  `fulltext_requests_per_person_day`, `fulltext_requests_per_instance_day`, and
  for Phase 5 `call_page_fetches_per_person_day`. The deployment profiles give
  defaults (proposed: personal unlimited; lab, department and institution 25
  per person per day; instance unlimited), and the operator changes them with
  `ops/mycelium config`. Staff can override a person's, lab's or department's
  limit on the admin page, as with the other limits; an override wins over the
  file. With billing on, an entitlement feature `fulltext`, read through
  `billing.entitlements`.
- **D-4 Mylo in the demo** may read open-access papers that are already stored,
  to answer a question. It never reads licensed copies and is never offered a
  fetch.

## The demo rule (non-negotiable)

The demo door (`web/backend/apps/demo/middleware.py`) refuses unsafe methods
but **passes every `GET`**, so a `GET …/file/` download route would get through
unless it is closed explicitly. Three layers:

1. **Server, route level:** add `"api/tools/fulltext"` to `ALWAYS_REFUSED` in
   the demo middleware, so every full-text route under `/api/demo/` answers
   `403 demo_read_only`, `GET` included.
2. **Server, function level:** every full-text view and agent handler also
   refuses a demo viewer (`apps.demo.world.is_demo_user`), so a route added
   later, or reached another way, is still refused. The fetch functions
   (papers and call pages) are never offered to the demo viewer, and the
   approval endpoint refuses one; Mylo's read handlers follow D-4.
3. **App:** the full-text control is not rendered under `/demo` (the
   `DemoProvider` context). This layer is cosmetic; layers 1 and 2 are the
   guarantee.

Tests: a demo request to each full-text route (including the file download)
is refused; the existing sweep over every URL pattern still passes; a Mylo turn
as the demo viewer proposes no fetch and cannot read a licensed paper.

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
| `items/<content_id>/` | GET | what the button needs for one corpus paper: availability, the stored document if any, the latest request for it, and whether this person may download it (D-1) |
| `check/` | POST | `{content_ids}` or `{identifiers}` → availability per paper; fetches nothing (`service.check`) |
| `requests/` | POST | `{content_ids}` → 202 with queued requests (`service.request(..., background=True)`); limit-checked (D-3) |
| `requests/<uuid>/` | GET | status, `explanation`, `retryable`, `next_steps` |
| `requests/<uuid>/retry/` | POST | re-queue if retryable (counts against the limit) |
| `documents/<uuid>/` | GET | metadata, source, licence, size |
| `documents/<uuid>/markdown/` | GET | the markdown rendering (D-1 for licensed) |
| `documents/<uuid>/file/` | GET | the original (PDF/XML/HTML), `Content-Disposition: attachment`, served from `data/fulltext/` (D-1 for licensed) |
| `help/`, `help/<topic>/` | GET | PubMedExtraction's help text, adapted: identifiers, statuses, sources |

- **Settings:** `[tools.fulltext] licensed_institutions` (D-1); `[limits]`
  keys (D-3) in `web/backend/config/instance.py` and the profiles; per-object
  overrides on the admin page.
- **Permissions:** signed in and verified (`require_verified_email`); the
  corpus item must be one the person can see; licensed content per D-1; a
  person sees only their own requests.
- **Audit:** an `AuditEvent` for every request, every licensed download, and
  every licensed refusal.
- **Paths:** the file view resolves the stored path under
  `config.data_root()` and refuses anything outside it.
- **Demo:** layers 1 and 2 above.
- **Docs:** `docs/api-contract.md`, `docs/repo-map.md`,
  `docs/configuration.md`, `tools/fulltext/README.md`, the configure skill.

Validation: `ops/test-fast.sh tools/fulltext tools/_framework/tests web/backend/apps/demo web/backend/config`,
then `make test-fast`.

**Phase 1 as built.** As above, with these differences: a retry is a new
request (so it counts against the limit and keeps the failed one's history);
requests take corpus papers only (`check/` also takes bare identifiers); the
`lab` profile stays unlimited (department and institution default to 25 per
person), so its "no limits" promise holds; staff overrides are a
`FulltextLimit` row in Django admin, not yet on the staff admin page; and the
`fulltext` entitlement sits on the Spore line with Mylo, which only matters
when billing is on. Mylo now refuses to read a licensed copy to anyone not
placed at a listed institution (D-1), and reads the demo viewer open copies
only (D-4).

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
- **limit reached**: says the limit and when it resets;
- **not allowed**: a licensed copy for an account not verified at a
  subscribing institution (D-1); says why, offers the open-access route if
  there is one.

Hidden in the demo. Keyboard, contrast, reduced motion and phone width per
`docs/skills/ui-frontend.md` and `mobile-friendly.md`.

Validation: `tsc --noEmit`, ESLint, and a browser check at `localhost:11050`
of each state on desktop and phone, plus `/demo` showing no control.

**Phase 2 as built.** A "Full text" section in the opened paper on the
papers feed (personal, lab and project share it), with every state above,
polling while a request runs, a side-panel reader that draws the markdown with
Mylo's safe renderer, and a download link. Not done: the compact form on
**cards**, because each card would ask the server (and the resolver) on its
own; it needs the feed payload to say whether a paper is stored. The search
and saves pages, which open papers through their own views, do not show it
yet. Every full-text route now also answers without its trailing slash: the
dev proxy strips it, and Django's redirect looped.

### Phase 3 — Mylo asks before fetching (the confirmation flow, D-2)

Build the designed confirmation from `docs/plans/mylo-agent/permissions.md`
for the first time, narrowly:

- **Loading:** `LOADABLE_RISKS` admits `external` for functions that declare
  it; a thread runs in `ask` mode when the person and their org allow it
  (`[tools.agent] max_risk` and the org policy's `max_risk` move from `read` to
  `external` only where set; the default stays `read`, so an instance opts in).
- **The loop:** a `confirm` verdict appends an `approval` event with the
  function, its arguments, the risk and a one-line reason, and ends the turn
  `waiting`. Nothing runs before the answer.
- **Approving:** only the caller may approve; the approval is re-checked
  through `decide` at the moment it is given (the role, the limit, D-1); it
  expires after 24 hours; there is no "always" in this pass. A "no" is told to
  Mylo as a result, so it answers from what it has and says so.
- **Surfaces:** a card with Fetch / Not now on the web; ephemeral buttons
  visible only to the caller in Discord; yes/no in the CLI.
- **First function:** `fulltext_request_paper(item)`, risk `external`, limit-
  checked (D-3), never offered to the demo viewer.
- **New read functions:** `fulltext_sources` (what this instance can reach),
  `fulltext_request_status` (where a request stands), `fulltext_stored`
  (papers already stored for this person, lab or project).
- **Skill:** `paper-question` checks availability first; if a copy can be had
  but is not stored, it says it can only answer from the abstract and asks
  whether to fetch the paper, instead of answering from the abstract alone.

Validation: `tools/agent/tests`, `tools/_framework/tests` (exports,
platform-import ratchet, golden), a gate test that nothing `external` runs
without an approval (including approvals from another person, expired ones,
and the demo viewer), and a scripted Mylo turn as a lab member on the web and
in the Discord test server. Register the gate test under
`docs/research/experiments/` like the earlier gate runs.

### Phase 3 as built (2026-11-28)

- **Mode.** `permissions.mode_for(caller)` is `ask` when `[tools.agent]
  max_risk = "external"` and someone with an account is asking (never the demo
  viewer or a guest), else `read`. The default stays `read`: an instance opts
  in with `ops/mycelium config set tools.agent.max_risk external`. An org
  policy's `max_risk` is now `""` when never chosen (migration
  `agent.0007_approvals` turns every stored `read` into `""`, since `read` was
  the only value possible before); an org that sets `read` keeps Mylo reading.
- **Spec.** `AgentFunction.prepare` (`tools._framework.agentspec`) and
  `Proposal`: a function that needs a yes settles what needs none first.
  `LOADABLE_RISKS = ("read", "external")`; an external function may not be
  offered to guests (a declaration problem).
- **Flow.** `dispatch` returns `status: "confirm"` with the proposal; the loop
  writes an `approval` event (function, label, summary, detail, risk, asker,
  `expires_at`) and ends `waiting`; `service.approve` checks the open card, the
  asker, the expiry and the gate (with `approved=True`), then writes an
  `approval_reply`; the next turn runs the call with `approved=True` (every
  layer decided again). A no / expiry / new message writes a `declined` result.
  A call left without its card by a crash is refused on resume
  (`needs_approval`). One card per step. The activity view strips `args`.
- **Functions** (`tools/fulltext/agent.py`): `fulltext_request_paper`
  (external; prepare refuses unverified, unentitled, demo, no identifiers,
  limit spent, and answers already-stored / already-running without asking;
  the handler checks again, starts the request through `asking.start(...,
  via="mylo")` — the same code as the app's button, so the same limit and
  audit — and waits up to 45 s so Mylo can usually read the paper in the same
  turn), `fulltext_request_status`, `fulltext_sources`, `fulltext_stored`
  (papers someone in this person's lab asked for; never who).
- **Surfaces.** Web: `POST /api/tools/agent/threads/<id>/approve/` `{call_id,
  approve}`, and an approval card (Fetch / Not now) above the composer.
  Discord: `surfaces/discord.approval_card` / `approve` (the asker by the
  interaction's Discord id, the account resolved again); the bot shows Fetch /
  Not now in a DM or a private answer, and in a shared channel only a
  **Review** button that opens the card ephemerally to the asker. CLI:
  `manage.py agent chat` asks "Go ahead? [y/N]".
- **Skill.** `paper-question` checks availability first and offers the fetch
  instead of answering from the abstract alone.
- **Validation.** `tools/agent/tests/test_approvals.py`,
  `test_discord_approvals.py`, `mylo/tests/test_chat_cog.py` (ApprovalTests),
  `tools/fulltext/tests/test_agent.py`, the turn model tests; recorded as
  `EXP-2026-11-029` (28/28 scenarios, 0 runs without a valid yes; C-061).
  **Not done:** a live model run and a scripted turn in the Discord test
  server (both need the running stack; Q-106).

### Phase 4 — bulk (optional, after use shows a need)

"Get the full text of my saved papers / this slate": one `POST requests/`
with many items under one `batch` (the model already has it), a batch status
view, and PubMedExtraction's per-job "what came back and why not" summary as
an endpoint rather than a README file. Queued at a low priority so a single
person's click is never stuck behind a batch.

### Phase 5 — addendum: the call's own page for grants and fellowships

**Why.** A grant's or fellowship's description in Mycelium is a short
model-written summary of what the collector saw, verified against it
(`tools/retrieval/collect/extract.py`). Funders' own pages, and the
solicitation PDFs they link to, carry what a summary leaves out: eligibility
detail, budget caps, required documents, contacts, and changes posted after
collection. The collector already fetches call pages for terse sources
(`grants/enrich.py`), so the fetching parts exist.

**What Mylo gains.**

- `opportunity_read_source(item)`, **read**: the source text the collector
  already stored for this call (the raw store under `data/collect`), when
  there is one. No network.
- `opportunity_fetch_page(item)`, **external**, behind the Phase 3 approval:
  when the stored text is missing, thin, or older than the call's last change,
  Mylo says so and asks; on yes it fetches the item's **own `source_url`**,
  plus PDFs that page links to on the same funder domain, and converts them
  (`html_to_text`, the fulltext engine's PDF converter). Limit-checked
  (`call_page_fetches_per_person_day`, D-3).
- Skill `grant-fit` and `who-should-apply`: read the stored source before
  answering a detail question; offer the fetch when the answer is not there.

**Rules.**

- **No open fetcher.** Only the item's stored `source_url` and same-domain
  links found on that page, never a URL from the model or the person. Refuse
  private and link-local addresses, cap redirects, size and time. Reuse
  `PoliteClient`'s rate limits and robots handling.
- **The page is untrusted data.** It is shown to Mylo inside `<untrusted>` like
  paper text, and nothing on it can change what Mylo is allowed to do.
- **What is stored.** A fetched page is kept as a snapshot keyed to the item,
  with the fetch time and content hash, so the next person's question reads it
  without fetching again. Where it lives (a page kind in `tools/fulltext`
  beside papers, or the retrieval tool's raw store) is decided at the start of
  this phase; either way it reads through one exported door.
- **It does not change ranking.** A fetched page never rewrites the verified
  summary, the embedding or the match. If the page shows the summary is wrong
  (a moved deadline, a changed eligibility), that is reported for the next
  collector run, not patched in place.
- **Demo:** the read function follows D-4 (stored public pages only); the
  fetch is never offered.

Fellowships work the same way: the Illinois Fellowship Finder records keep
each fellowship's `source_url`.

Validation: `tools/retrieval` and `tools/agent` tests, an SSRF test set
(private addresses, redirects to them, other domains, oversized bodies), and a
scripted Mylo turn on a real NIH and NSF call.

## What changes

- **New routes:** `/api/tools/fulltext/…` (Phase 1).
- **Config:** `[tools.fulltext] licensed_institutions` (D-1); `[limits]`
  `fulltext_requests_per_person_day`, `fulltext_requests_per_instance_day`,
  `call_page_fetches_per_person_day` with profile defaults and admin-page
  overrides (D-3).
- **Entitlement:** `fulltext` if billing is on (D-3).
- **Demo:** `ALWAYS_REFUSED` gains `api/tools/fulltext`; the approval endpoint
  refuses the demo viewer.
- **Agent:** the confirmation flow (`ask` mode, approvals) and `external` risk
  loading; `fulltext_request_paper`, `opportunity_fetch_page` (external), four
  read functions; skill text.
- **Docs:** `api-contract.md`, `repo-map.md`, `configuration.md`, tool READMEs,
  `docs/plans/mylo-agent/permissions.md` (mark the confirmation as built),
  `goals.md` (fulltext gets an app surface), changelog.

## Measuring it

EXP-2026-11-004 measured 0.54 full text on 200 live-corpus papers with **free
sources only**. Once Phase 0's keys are on, rerun the same 200 as an amendment
to that experiment (or a new one), recorded under `docs/research/experiments/`,
and say in the app's copy only what that measurement supports. Phase 3's gate
test and Phase 5's call-page answers are recorded the same way.

## Not in this plan

- Running PubMedExtraction's FastAPI service beside Mycelium, or a second job
  store.
- Users entering their own publisher keys (keys stay the instance's).
- MinIO or any object storage: files stay under `data/`.
- Fetching papers or call pages ahead of time in the nightly run.
- Mylo fetching anything without the person's explicit yes, or a standing
  "always fetch" approval.
- Claim/stance, hypothesis, or deep-Q&A engines. They read through this tool
  later.
