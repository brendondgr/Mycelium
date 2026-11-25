"""A person's region hides calls limited to the other region from their feed.

Only a person's own feed reads their region; a lab's feed shows the same call and
judges it through its own "Can we use this?" country check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from apps.accounts.models import Lab, LabMembership
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from tools.recommendation.models import RelevanceScore
from tools.recommendation.opportunities import _out_of_region_ids
from tools.recommendation.targets import applicant_region, target_for_user
from tools.retrieval.models import ContentItem

RECORDS = json.loads(
    (Path(__file__).parent / "fixtures" / "usability_records.json").read_text()
)


def _grant(key: str) -> ContentItem:
    meta = dict(RECORDS[key])
    meta["deadline_date"] = "2099-01-15"
    meta["prune_after"] = "2099-01-15"
    return ContentItem.objects.create(
        type=ContentItem.Type.GRANT,
        source="open-collector",
        external_id=key,
        metadata=meta,
    )


def _set_region(user: User, region: str) -> None:
    interests = dict(user.profile.interests or {})
    eligibility = dict(interests.get("eligibility") or {})
    interests["eligibility"] = {**eligibility, "region": region}
    user.profile.interests = interests
    user.profile.save(update_fields=["interests"])


@pytest.fixture
def reader(db):
    user = User.objects.create_user("ana")
    for key in ("eu_horizon", "nsf_us_only", "nih_missing_fields"):
        RelevanceScore.objects.create(
            content=_grant(key), target_user=user, score=0.8,
            signals={"suggested": True},
        )
    return user


def _feed_ids(user: User) -> set[str]:
    client = APIClient()
    client.force_authenticate(user)
    data = client.get("/api/opportunities/grants/").data
    return {item["metadata"]["title"] if "metadata" in item else item["title"]
            for item in data["items"]}


@pytest.mark.django_db
def test_anywhere_shows_every_call(reader) -> None:
    assert len(_feed_ids(reader)) == 3


@pytest.mark.django_db
def test_applying_from_the_us_hides_the_eu_call(reader) -> None:
    _set_region(reader, "us")
    titles = _feed_ids(reader)
    assert len(titles) == 2
    assert RECORDS["eu_horizon"]["title"] not in titles


@pytest.mark.django_db
def test_applying_from_europe_hides_the_us_only_call(reader) -> None:
    _set_region(reader, "europe")
    titles = _feed_ids(reader)
    assert len(titles) == 2
    assert RECORDS["nsf_us_only"]["title"] not in titles


@pytest.mark.django_db
def test_a_lab_feed_ignores_a_members_region(reader) -> None:
    _set_region(reader, "us")
    lab = Lab.objects.create(name="Reef Lab", slug="reef")
    LabMembership.objects.create(user=reader, lab=lab, role=LabMembership.Role.OWNER)
    eu = ContentItem.objects.get(external_id="eu_horizon")
    RelevanceScore.objects.create(
        content=eu, target_lab=lab, score=0.8, signals={"suggested": True}
    )
    client = APIClient()
    client.force_authenticate(reader)
    data = client.get(f"/api/labs/{lab.slug}/recommendations/").data
    assert len(data["grants"]) == 1


@pytest.mark.django_db
def test_matching_leaves_out_the_other_regions_calls(reader) -> None:
    _set_region(reader, "us")
    reader.profile.refresh_from_db()
    ids = _out_of_region_ids(target_for_user(reader), ContentItem.Type.GRANT)
    assert ids == [ContentItem.objects.get(external_id="eu_horizon").id]


@pytest.mark.django_db
def test_matching_hides_nothing_for_anywhere(reader) -> None:
    assert _out_of_region_ids(target_for_user(reader), ContentItem.Type.GRANT) == []


@pytest.mark.django_db
def test_matching_never_region_filters_conferences(reader) -> None:
    _set_region(reader, "us")
    reader.profile.refresh_from_db()
    assert (
        _out_of_region_ids(target_for_user(reader), ContentItem.Type.CONFERENCE) == []
    )


def test_applicant_region_reads_the_eligibility_block() -> None:
    assert applicant_region({"eligibility": {"region": "Europe "}}) == "europe"
    assert applicant_region({"eligibility": {}}) == ""
    assert applicant_region(None) == ""
