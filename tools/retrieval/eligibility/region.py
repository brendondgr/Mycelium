"""Where an applicant must apply *from*: the region a grant or fellowship is
limited to, read from its record.

A person picks where they apply from in Settings — ``us``, ``europe``, or
nothing ("anywhere", the default, because Mylo does not know where someone is
and must not narrow their feed on a guess). An item limited to the *other*
region is then hidden from their grants and fellowships: a Horizon Europe call
is not something a US lab can lead, and a US federal call that says foreign
organisations are not eligible is not something a European one can.

:func:`item_region` returns ``"us"``, ``"europe"``, or ``""``. ``""`` means the
record does not tie the item to either region, and such an item is never hidden.
The rule is the same as everywhere else in eligibility: **a restriction this
module did not read must never be invented**. So a US federal call is ``"us"``
only when its own eligibility text says non-US applicants cannot apply; the rest
stay open to everyone, and the feed card's "Can we use this?" country check
(:mod:`tools.delivery.usability`) still tells a reader what is unclear.

A lab, department or project has no setting of its own: its region is read from
the country on its profile (:func:`region_for_country`), the same field its
"Can we use this?" country check reads.

Conferences have no applicant region — anyone can submit or attend — and are
never classified.

Pure: no database, no network, and nothing about people — the region a person
applies from is read by ``tools.recommendation.targets.applicant_region``. Other
tools reach this module through :mod:`tools.retrieval.read`. The callers that
hide items are
``tools.recommendation.opportunities`` (before ranking, so a theme's slate fills
with calls the reader can apply for), ``tools.recommendation.fellowships`` (a
hard eligibility gate), and the feed and report reads in ``tools.delivery``
(so a changed setting takes effect on the next page load, not the next night).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

US, EUROPE = "us", "europe"
#: The values a person may choose; ``""`` is "anywhere".
REGIONS = (US, EUROPE)
REGION_LABELS = {US: "the United States", EUROPE: "Europe"}

#: EU member states plus the countries associated to Horizon Europe across all
#: its pillars. A university elsewhere can still join a consortium, usually
#: unfunded.
HORIZON_COUNTRIES = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES "
    "SE NO IS LI GB CH IL TR UA RS MD ME MK AL BA GE AM TN FO".split()
)
# The settings page labels a lab's or department's country with a copy of this
# list (web/app/src/lib/portal/region.ts): change both together.

#: Collector sources that list US federal calls.
US_FEDERAL_SOURCES = frozenset({"grants_gov", "nsf", "nih_guide", "sam_gov", "sbir"})
#: US small-business programmes: the applicant must be a US small business.
_US_ONLY_SOURCES = frozenset({"sbir"})
_EU_SOURCES = frozenset({"eu_portal"})
_EU_FUNDERS = frozenset({"european commission"})

#: An eligibility sentence that limits applicants to US organisations.
US_ONLY_TEXT = re.compile(
    r"located in the (?:U\.?S\.?|United States)|(?:U\.?S\.?|domestic) "
    r"(?:institutions|organizations)|campus located in the U",
    re.IGNORECASE,
)
#: "Non-domestic (non-U.S.) Entities (Foreign Institutions) are not eligible".
_FOREIGN_NOT_ELIGIBLE = re.compile(
    r"\b(?:non-domestic|foreign)\s+(?:\(non-U\.?S\.?\)\s+)?"
    r"(?:entities|institutions|organi[sz]ations)\b[^.]{0,60}?"
    r"\bare\s+not\s+(?:eligible|allowed|permitted)",
    re.IGNORECASE,
)
#: "Non-domestic (non-U.S.) Entities (Foreign Institutions) are eligible to apply".
_FOREIGN_ELIGIBLE = re.compile(
    r"\b(?:non-domestic|foreign)\s+(?:\(non-U\.?S\.?\)\s+)?"
    r"(?:entities|institutions|organi[sz]ations)\b[^.]{0,60}?"
    r"\b(?:are|is)\s+(?:eligible|allowed|permitted)",
    re.IGNORECASE,
)

#: Illinois Fellowship Finder citizenship facets.
_US_FACET = "US Citizens, Nationals, or Permanent Residents"
#: A fellowship sentence naming European citizenship as who may apply.
_EUROPEAN_CITIZENS = re.compile(
    r"\b(?:European|EU|E\.U\.)\s+(?:citizens|nationals)\b"
    r"|\bcitizens?\s+of\s+(?:an?\s+)?(?:EU|European(?:\s+Union)?)\s+"
    r"(?:member\s+)?(?:state|country|countries)\b",
    re.IGNORECASE,
)


def normalize(region: str | None) -> str:
    """A stored or submitted region as one of :data:`REGIONS`, or ``""``."""
    value = (region or "").strip().lower()
    return value if value in REGIONS else ""


def region_for_country(code: str | None) -> str:
    """The region an institution in ``code`` (ISO 3166-1 alpha-2) applies from.

    ``US`` is the United States; a country that can lead Horizon Europe calls
    (:data:`HORIZON_COUNTRIES`) is Europe; any other country, or none, is
    ``""`` — anywhere — because neither region's restriction fits it, and an
    unknown country must not narrow a feed.
    """
    code = (code or "").strip().upper()
    if code == "US":
        return US
    if code in HORIZON_COUNTRIES:
        return EUROPE
    return ""


def _text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Iterable) and not isinstance(value, (bytes, dict)):
        return " ".join(str(part) for part in value if part)
    return ""


def grant_region(metadata: dict) -> str:
    """``"europe"`` for an EU-portal call, ``"us"`` for a US-only federal call."""
    sources = set(metadata.get("contributing_sources") or [])
    source = metadata.get("source")
    if isinstance(source, str):
        sources.add(source)
    funder = (metadata.get("funder_canonical") or metadata.get("funder") or "")
    if sources & _EU_SOURCES or funder.strip().lower() in _EU_FUNDERS:
        return EUROPE
    if sources & _US_ONLY_SOURCES:
        return US
    if sources & US_FEDERAL_SOURCES:
        text = _text(metadata.get("eligibility"))
        if _FOREIGN_NOT_ELIGIBLE.search(text):
            return US
        if US_ONLY_TEXT.search(text) and not _FOREIGN_ELIGIBLE.search(text):
            return US
    return ""


def fellowship_region(metadata: dict) -> str:
    """``"us"`` for a US-citizens-only award, ``"europe"`` for a European-only one.

    The European reading is deliberately narrow: an award is ``"europe"`` only when
    its facets do not open it to US citizens *and* its eligibility names European
    citizens. Plenty of US-listed awards fund research in Europe; that does not
    make them closed to people applying from the US.
    """
    facets = metadata.get("facets") or {}
    citizenship = set(facets.get("citizenship") or [])
    flags = metadata.get("flags") or {}
    us_only = bool(flags.get("requires_us_citizenship")) or citizenship == {_US_FACET}
    if us_only:
        return US
    if _US_FACET not in citizenship and _EUROPEAN_CITIZENS.search(
        _text(metadata.get("eligibility"))
    ):
        return EUROPE
    return ""


def item_region(item_type: str, metadata: dict | None) -> str:
    """The region ``item_type``'s record limits applicants to, or ``""``."""
    metadata = metadata or {}
    if item_type == "grant":
        return grant_region(metadata)
    if item_type == "fellowship":
        return fellowship_region(metadata)
    return ""


def open_to(item_type: str, metadata: dict | None, region: str) -> bool:
    """May someone applying from ``region`` apply? Always true for "anywhere"."""
    region = normalize(region)
    if not region:
        return True
    limited_to = item_region(item_type, metadata)
    return not limited_to or limited_to == region


def region_gate_label(limited_to: str) -> str:
    """The reason shown when an item is hidden for its region."""
    return f"Open only to applicants in {REGION_LABELS.get(limited_to, limited_to)}"
