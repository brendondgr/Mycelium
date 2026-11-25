"""Where an applicant must apply from, read from a grant or fellowship record.

The rule under test is the one every eligibility reader keeps: a restriction the
record does not state is never invented, so "anywhere" hides nothing and an item
that names no region stays open to everyone.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.retrieval.eligibility.region import (
    EUROPE,
    US,
    fellowship_region,
    grant_region,
    item_region,
    normalize,
    open_to,
    region_gate_label,
)

RECORDS = json.loads(
    (
        Path(__file__).parents[2] / "delivery" / "tests" / "fixtures"
        / "usability_records.json"
    ).read_text()
)

US_FACET = "US Citizens, Nationals, or Permanent Residents"
INTL_FACET = "International Students"


def test_an_eu_portal_call_is_limited_to_europe() -> None:
    assert grant_region(RECORDS["eu_horizon"]) == EUROPE


def test_a_european_commission_funder_is_limited_to_europe() -> None:
    assert grant_region({"funder_canonical": "European Commission"}) == EUROPE


def test_a_federal_call_that_says_us_only_is_limited_to_the_us() -> None:
    assert grant_region(RECORDS["nsf_us_only"]) == US


def test_a_federal_call_that_names_no_region_stays_open() -> None:
    assert grant_region(RECORDS["nih_missing_fields"]) == ""
    assert grant_region(RECORDS["small_business_only"]) == ""


def test_foreign_entities_not_eligible_reads_as_us_only() -> None:
    meta = {
        "contributing_sources": ["nih_guide"],
        "eligibility": "Non-domestic (non-U.S.) Entities (Foreign Institutions) "
        "are not eligible to apply.",
    }
    assert grant_region(meta) == US


def test_foreign_entities_eligible_keeps_a_us_campus_call_open() -> None:
    meta = {
        "contributing_sources": ["nih_guide"],
        "eligibility": "Domestic institutions may apply. Non-domestic (non-U.S.) "
        "Entities (Foreign Institutions) are eligible to apply.",
    }
    assert grant_region(meta) == ""


def test_sbir_is_us_only_whatever_its_text() -> None:
    assert grant_region({"contributing_sources": ["sbir"]}) == US


def test_us_citizens_only_fellowship_is_limited_to_the_us() -> None:
    meta = {"facets": {"citizenship": [US_FACET]}}
    assert fellowship_region(meta) == US


def test_the_us_citizenship_flag_also_counts() -> None:
    meta = {"facets": {"citizenship": []}, "flags": {"requires_us_citizenship": True}}
    assert fellowship_region(meta) == US


def test_a_european_citizens_fellowship_is_limited_to_europe() -> None:
    meta = {
        "facets": {"citizenship": [INTL_FACET]},
        "eligibility": [
            "May be European citizens working in Europe or overseas, or "
            "non-European citizens pursuing their PhD project in Europe."
        ],
    }
    assert fellowship_region(meta) == EUROPE


def test_a_fellowship_open_to_us_citizens_is_never_europe_only() -> None:
    meta = {
        "facets": {"citizenship": [US_FACET, INTL_FACET]},
        "eligibility": ["Must be US scholars or EU citizens holding a French degree."],
    }
    assert fellowship_region(meta) == ""


def test_conferences_have_no_region() -> None:
    assert item_region("conference", RECORDS["conference_two_rounds"]) == ""


@pytest.mark.parametrize("region", ["", None, "anywhere", "mars"])
def test_anywhere_hides_nothing(region) -> None:
    assert open_to("grant", RECORDS["eu_horizon"], region)
    assert open_to("grant", RECORDS["nsf_us_only"], region)


def test_a_region_hides_only_the_other_regions_calls() -> None:
    assert not open_to("grant", RECORDS["eu_horizon"], US)
    assert open_to("grant", RECORDS["nsf_us_only"], US)
    assert open_to("grant", RECORDS["nih_missing_fields"], US)
    assert not open_to("grant", RECORDS["nsf_us_only"], EUROPE)
    assert open_to("grant", RECORDS["eu_horizon"], EUROPE)
    assert open_to("grant", RECORDS["nih_missing_fields"], EUROPE)


def test_normalize_keeps_only_known_regions() -> None:
    assert normalize("Europe ") == EUROPE
    assert normalize("US") == US
    assert normalize("anywhere") == ""
    assert normalize(None) == ""


def test_gate_label_names_the_region() -> None:
    assert region_gate_label(EUROPE) == "Open only to applicants in Europe"
