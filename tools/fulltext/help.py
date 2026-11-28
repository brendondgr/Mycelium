"""``GET /api/tools/fulltext/help/``: what a caller (a person's script, or Mylo)
needs to ask for papers and read the answers.

Adapted from the PubMedExtraction service's ``/api/help``, which this tool's
engine was ported from. Statuses are generated from the model, so the list
cannot drift from the code.
"""

from __future__ import annotations

from .models import FulltextRequest

OVERVIEW = """\
# Full text

Mycelium can fetch the full text of a paper in its corpus, keep the original
(PDF, JATS XML or HTML) and a markdown rendering, and say plainly why when it
cannot. You never choose the source: PubMed Central or arXiv when the paper is
deposited there, the publisher's own API when the instance holds a key for the
DOI's publisher (Elsevier, Wiley, Springer Nature), then the open-access
locators (Unpaywall, OpenAlex, Crossref, CORE, Semantic Scholar).

## Workflow

1. `GET items/<content_id>/` for a corpus paper: is it stored, can it be had,
   is a request already running, and may you download it. `POST check/`
   answers the same for several papers or bare identifiers. Neither fetches.
2. `POST requests/` with `{"content_ids": [...]}` asks for the papers. It
   answers at once (202) with one request each; a paper already stored needs
   no request. Each request counts against the daily limit (`help/limits`).
3. `GET requests/<id>/` until `finished` is true. A failure says why in
   `explanation`, and `retryable` says whether trying again can help:
   `POST requests/<id>/retry/` asks again (a new request).
4. `GET documents/<id>/markdown/` to read it; `GET documents/<id>/file/` for the
   original. A copy fetched under the instance's subscription goes only to
   accounts verified at a subscribing institution (`help/access`).
"""

IDENTIFIERS = """\
# Identifiers (for `check/`)

A string or an object. Strings: a PMID (`31234567`), a PMCID (`PMC7286232`), a
DOI (`10.1016/...`, `doi:`, or a `doi.org` URL), an arXiv id
(`2101.00001`, `hep-th/9901001`), or a PubMed, PMC, Europe PMC, arXiv or
publisher URL that contains one of those. Objects: any of `pmid`, `pmcid`,
`doi`, `arxiv`, `title`; when they disagree the answer is
`identifier_mismatch`, never the wrong paper. A bare title is used only when
exactly one PubMed article has it. Copy identifiers from the source; never
build one from memory.
"""

AVAILABILITY = """\
# Availability (from `items/` and `check/`)

| value | means |
|---|---|
| `stored` | already retrieved; read it now |
| `open` | a legal open copy is known (PMC deposit, arXiv, Unpaywall) |
| `subscription` | the publisher's key is live here; entitlement shows on fetching |
| `unavailable` | no open copy known and no live publisher key |
| `unknown` | could not tell; a request will still try the locators |

Anything else is the resolver stopping: the identifier is wrong or missing.
"""

ACCESS = """\
# Who may have what

- Any signed-in, verified account may check, request, read and download
  open-access copies.
- A copy fetched under the instance's publisher subscription (`licensed: true`)
  goes only to accounts verified at an institution the operator lists in
  `[tools.fulltext] licensed_institutions`. Others are refused with
  `licensed_copy`, and the refusal is recorded.
- Every licensed download is recorded in the audit log.
- The public demo has no full text: every route here is refused there.
"""

LIMITS = """\
# Limits

Requests per person per day, and per instance per day, are set by the
operator (`limits.fulltext_requests_per_person_day`,
`limits.fulltext_requests_per_instance_day`); staff may override them for a
person, lab or department. `GET limits/` shows yours. Every request counts,
whatever came of it; asking for a paper that is already stored costs nothing.
Over the limit, `requests/` answers 429 with `limit_reached` and when it resets.
"""


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def statuses() -> str:
    rows = "\n".join(
        f"| `{value}` | {label} | {_yes(value in FulltextRequest.FINISHED)} |"
        for value, label in FulltextRequest.Status.choices
    )
    return (
        "# Request statuses\n\n| status | means | finished |\n|---|---|---|\n"
        + rows
        + "\n\n`retryable` on a finished request says whether asking again can "
        "help (quota, rate limits, a source that was down). Do not retry "
        "`invalid_identifier`, `not_found` or `identifier_mismatch` unchanged.\n"
    )


def topics() -> dict[str, str]:
    return {
        "identifiers": IDENTIFIERS,
        "availability": AVAILABILITY,
        "statuses": statuses(),
        "access": ACCESS,
        "limits": LIMITS,
    }
