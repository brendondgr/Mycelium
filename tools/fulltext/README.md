# Fulltext

Gets the paper itself. Given a paper identifier (PMID, PMCID, DOI, arXiv id,
or a PubMed / PMC / doi.org / publisher / arXiv URL), it checks whether a legal
copy can be reached, fetches it, and keeps the original (PDF / JATS XML / HTML)
plus a markdown rendering. It is the read path later tools (the claim-stance
and hypothesis engines in `docs/goals.md`) use to read whole papers instead of
abstracts.

| | |
|---|---|
| Depends on | `retrieval` |
| Exports | `read`, `service`, `events` |
| Config | `[tools.fulltext]` in `mycelium.toml` |
| Nightly stages | — |
| API | `api/tools/fulltext/` (`views.py`, `urls.py`; help at `help/`) |

## The engine

`engine/` is plain Python with no Django imports, ported from the
PubMedExtraction project. It resolves every identifier against PubMed, the
arXiv API, Crossref and DataCite before fetching anything (so a PMID and DOI of
different papers stop as `identifier_mismatch` instead of fetching the wrong
one), routes each paper only to the sources that can serve it (a DOI prefix
names its publisher, so Wiley's daily quota is never spent on an Elsevier
paper), and explains every failure in words, with whether retrying can help.

| Module | Does |
|---|---|
| `engine/identifiers.py` | parses identifiers and URLs; no network |
| `engine/resolver.py` | verifies identifiers and fetches metadata; batched PMC efetch |
| `engine/routing.py` | which sources to ask, and the plain-words explanation |
| `engine/fetcher.py` | one method per source; deadlines, quota stops, strike-outs |
| `engine/convert.py` | JATS, Elsevier XML, HTML and PDF to markdown |
| `engine/state.py` | switch-offs, throttles and remembered answers, shareable between workers |
| `engine/cache.py` | the on-disk response cache, one file per key, atomic writes |
| `engine/pipeline.py` | `Engine`: `resolve()`, `fetch()`, `sources()` |
| `engine/probe.py` | the live key check behind `fulltext_sources --check` |

### Sources

| Source | Needs | |
|---|---|---|
| PubMed Central, Europe PMC, arXiv | nothing | always on |
| Unpaywall | a real contact email | on whenever the instance has one |
| OpenAlex, Crossref, CORE, Semantic Scholar | nothing (a key only raises the rate limit) | always on |
| Elsevier, Springer Nature, Wiley | the instance's key | off without one |

Keys belong to the instance, set by its operator; users never enter them.
Elsevier and Wiley authorise by the IP address of the server making the
request, so they only serve subscription content when the instance runs on a
subscribing network. Elsevier additionally needs the library to enable the
full-text Article Retrieval API for the key (or an institutional token).

PDFs convert with `pypdf`, not `pymupdf4llm` (AGPL-3.0, incompatible with
Mycelium's Apache-2.0 licence): plain paragraphs without layout headings. The
original PDF is always kept.

## Configuration

`[tools.fulltext]` in `mycelium.toml` (`make config ARGS="explain tools.fulltext"`):
`sources` (which, in what order), `contact_email` (empty uses
`SCRAPER_CONTACT_EMAIL`), `min_chars`, `concurrency`, `disable_ttl_hours`,
`data_dir` (empty: `data/fulltext/`), `redis_url` (empty: the broker's host,
database 7).

The publisher keys are secrets, set in `.env` only: `ELSEVIER_API_KEY`,
`ELSEVIER_INST_TOKEN`, `SPRINGER_API_KEY`, `WILEY_TDM_TOKEN`, `CORE_API_KEY`.
The PubMed, OpenAlex and Semantic Scholar keys the literature scan already uses
are reused (`config.py` maps settings onto the engine's credential names).

```bash
manage.py fulltext_sources            # what is on, from the configuration alone
manage.py fulltext_sources --check    # ask each keyed provider, live
```

`--check` reports each source as `on`, `off` (no key), `key rejected`,
`key fine, not entitled from this network` (Elsevier: the Search API accepts
the key, the Article Retrieval API does not), `refused: token or network`
(Wiley answers a made-up token and a real token from the wrong network with
the same 403), `quota exhausted`, or `unreachable`.

## Storage and requests

| Piece | Where |
|---|---|
| `FulltextDocument` — one retrieved paper: ids, metadata, source, `licensed`, file paths, linked `ContentItem` | `models.py` |
| `FulltextRequest` — one identifier asked for: status, explanation, `retryable`, `next_steps`, route, every source's answer | `models.py` |
| `SourceVerdict` — the remembered definitive "no" answers, shared by every worker | `models.py` |
| Files: `data/fulltext/files/<aa>/<sha256>.<ext>` (original) and `.md` (document); `data_dir` moves it | `store.py` |
| Run requests: answer stored papers from the store, fetch the rest, store, audit, publish | `jobs.py`, Celery task `tools.fulltext.run_requests` in `tasks.py` |
| Switch-offs, strikes and throttles in Redis (its own database, default 7), so workers agree | `state.py` |

One store per instance. An open copy is readable by every signed-in, verified
user; a copy fetched under the instance's publisher keys (`licensed`) only by
accounts verified at an institution in `licensed_institutions` (see "Who may
have what" below). A fetch of licensed content (Elsevier, Wiley, Crossref publisher links,
Springer's subscription endpoint) writes an audit event,
`fulltext.licensed_fetch`. The `fulltext.retrieved` event fires once per newly
stored paper (`events.py`).

## The API

`api/tools/fulltext/` (`views.py`), refused to the public demo both at its
door and in the views. `GET help/` explains it to a script or an agent.

| Route | Method | Does |
|---|---|---|
| `items/<content_id>/` | GET | one corpus paper: availability (`?check=0` skips the lookup), the stored document, this person's latest request, their allowance |
| `check/` | POST | `{content_ids}` and/or `{identifiers}` (up to 20): availability, fetches nothing |
| `requests/` | GET, POST | this person's last 50 requests; `{content_ids}` (up to 20) queues one request per paper not already stored or running, all or nothing against the limit (429 `limit_reached`) |
| `requests/<id>/` | GET | where it stands (own requests only) |
| `requests/<id>/retry/` | POST | a new request for a finished, `retryable` failure; counts against the limit |
| `documents/<id>/` | GET | metadata and `may_read` |
| `documents/<id>/markdown/`, `documents/<id>/file/` | GET | the text, or the original as an attachment; licensed copies per `access.py` |
| `sources/`, `limits/`, `help/<topic>/` | GET | what the instance can reach, the allowance, the help topics |

Asking needs a verified address and, while billing is enforced, the
`fulltext` feature (Spore and up). Every request is audited
(`fulltext.request`).

### Who may have what (`access.py`)

- Open copies: any signed-in, verified account.
- Licensed copies (file, markdown, and Mylo reading them): only accounts placed
  at an institution in `[tools.fulltext] licensed_institutions`, by a verified
  address or an operator's grant, never a typed affiliation. Entries are
  directory names (`Florida State University`) or email domains (`fsu.edu`).
  Empty: nobody. Downloads and reads are audited
  (`fulltext.licensed_download`, `fulltext.licensed_read`), and so are refusals
  (`fulltext.licensed_refused`).

### Limits (`limits.py`)

`limits.fulltext_requests_per_person_day` and
`limits.fulltext_requests_per_instance_day` in `mycelium.toml` (unlimited on
the personal and lab profiles, 25 per person on department and institution).
Staff override them for a person, lab or department with a `FulltextLimit` row
in Django admin: the person's own row wins, else the most generous of their
labs' and departments' rows. Every request row counts; a paper already stored
costs nothing.

## What Mylo can read

`agent.py` gives the Mylo agent `fulltext_availability`, `fulltext_read_paper`
and `fulltext_search_paper` (line-numbered, with sections, always treated as
untrusted text) and the `doc:` reference kind, through `Tool.agent`. A paper
stored under the instance's publisher licence is shown to a lab at most, and
only to someone verified at a subscribing institution; an open one to anyone,
the public demo's viewer included. This tool never imports the agent.

Fetching a paper not yet stored spends publisher quota, so
`fulltext_request_paper` is risk `external`: offered only where the instance
set `[tools.agent] max_risk = "external"`, and run only after the person who
asked says yes on Mylo's approval card. Its `prepare` step answers a stored or
already-running paper without asking, and refuses (before anyone is asked)
an unverified or unentitled account, the demo, a paper without identifiers and
a spent daily limit. It starts the request through `asking.py`, the same code
as the app's button, so the limits, the audit row (`via: "mylo"`) and the
licence rules are the same; it waits up to 45 s so Mylo can usually read the
paper in the same turn. `fulltext_request_status` (the person's own
requests), `fulltext_sources` (what this instance can reach) and
`fulltext_stored` (papers someone in the person's lab asked for, never who)
are reads.

## Doors

What other code calls; the API above is built on these.

`service.py` — make it do something:

| Call | Does |
|---|---|
| `check(identifiers)` | per identifier: `stored`, `open` (PMC deposit, arXiv, or Unpaywall knows an open copy), `subscription` (the owning publisher's key is live), `unavailable`, `unknown`, or the resolver's stop status (`not_found`, …); plus the sources a request would try. Fetches no full text |
| `request(identifiers, requester=None, content_item=None, background=False)` | fetch and store; inline, or queued on a Celery worker |
| `retry(requests, only_retryable=True, background=False)` | run transient failures (quota, 5xx) again |
| `sources()` | each source, whether it is on here, and why not |

`read.py` — read what is stored (plain dataclasses, never querysets; takes a
`ContentItem` or an `ids` dict):

| Call | Returns |
|---|---|
| `document(item)` / `document_by_id(id)` | `Document`: ids, source, `licensed`, paths to the markdown and the original |
| `full_text(item)` | the stored markdown (metadata, abstract, full text), or `None` |
| `has_full_text(item)` | `bool` |
| `availability(item)` | `stored`, else what `service.check` says |
| `request_state(id)` | where one request stands |

```bash
manage.py fulltext_get 10.1371/journal.pone.0185809 arXiv:1706.03762
manage.py fulltext_get --check-only 10.1016/j.watres.2020.116073
manage.py fulltext_get --background 32723588   # needs a running Celery worker
```

## Tests

`uv run --directory web/backend pytest -c pyproject.toml ../../tools/fulltext`

The engine tests (`tests/engine/`) need no network and no database.
