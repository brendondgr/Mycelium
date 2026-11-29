"""A region hides calls limited to the other region from a feed.

A person chooses theirs; a lab, department or project reads its from the country
on its profile (a project from whoever owns it). A member's own choice never
changes a lab's feed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from apps.accounts.models import Department, DeptProfile, Lab, LabMembership, LabProfile
from apps.research.models import Project
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from tools.recommendation.models import RelevanceScore
from tools.recommendation.opportunities import _open_fellowships, _out_of_region_ids
from tools.recommendation.targets import (
    applicant_region,
    region_for_target,
    target_for_department,
    target_for_lab,
    target_for_project,
    target_for_user,
)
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


def _lab(country: str) -> Lab:
    lab = Lab.objects.create(name=f"Lab {country or 'none'}", slug=f"lab-{country}")
    LabProfile.objects.filter(lab=lab).update(country=country)
    lab.refresh_from_db()
    return lab


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("country", "region"), [("US", "us"), ("DE", "europe"), ("GB", "europe"),
                            ("CA", ""), ("", "")],
)
def test_a_labs_region_comes_from_its_country(country, region) -> None:
    lab = _lab(country)
    assert target_for_lab(lab).region == region
    assert region_for_target({"target_lab": lab}) == region


@pytest.mark.django_db
def test_a_us_lab_feed_hides_the_eu_call(reader) -> None:
    lab = _lab("US")
    LabMembership.objects.create(user=reader, lab=lab, role=LabMembership.Role.OWNER)
    for key in ("eu_horizon", "nsf_us_only"):
        RelevanceScore.objects.create(
            content=ContentItem.objects.get(external_id=key), target_lab=lab,
            score=0.8, signals={"suggested": True},
        )
    client = APIClient()
    client.force_authenticate(reader)
    grants = client.get(f"/api/labs/{lab.slug}/recommendations/").data["grants"]
    assert [g["title"] for g in grants] == [RECORDS["nsf_us_only"]["title"]]


@pytest.mark.django_db
def test_a_european_lab_is_matched_without_us_only_calls(reader) -> None:
    lab = _lab("FR")
    ids = _out_of_region_ids(target_for_lab(lab), ContentItem.Type.GRANT)
    assert ids == [ContentItem.objects.get(external_id="nsf_us_only").id]


@pytest.mark.django_db
def test_a_department_reads_its_own_country(reader) -> None:
    department = Department.objects.create(owner=reader, name="Biology")
    DeptProfile.objects.filter(department=department).update(country="US")
    department.refresh_from_db()
    assert target_for_department(department).region == "us"


@pytest.mark.django_db
def test_a_project_applies_from_its_owner(reader) -> None:
    lab = _lab("NL")
    lab_project = Project.objects.create(scope_lab=lab, name="Reef survey")
    _set_region(reader, "us")
    reader.profile.refresh_from_db()
    own = Project.objects.create(scope_user=reader, name="Thesis")
    assert target_for_project(lab_project).region == "europe"
    assert target_for_project(own).region == "us"


def test_lab_fellowships_leave_out_the_other_region() -> None:
    class _Item:
        def __init__(self, citizenship):
            self.metadata = {"facets": {"citizenship": citizenship}}

    us_only = _Item(["US Citizens, Nationals, or Permanent Residents"])
    open_award = _Item(["US Citizens, Nationals, or Permanent Residents",
                        "International Students"])
    assert _open_fellowships([us_only, open_award], "europe") == [open_award]
    assert _open_fellowships([us_only, open_award], "") == [us_only, open_award]


@pytest.mark.django_db
def test_a_department_sets_its_country_from_settings(reader) -> None:
    reader.profile.is_verified = True
    reader.profile.save(update_fields=["is_verified"])
    department = Department.objects.create(owner=reader, name="Physics")
    client = APIClient()
    client.force_authenticate(reader)

    response = client.patch(
        f"/api/auth/departments/{department.pk}/profile/",
        {"country": "de", "institution_type": "higher_ed"},
        format="json",
    )

    assert response.status_code == 200, response.data
    assert response.data["country"] == "DE"
    department.refresh_from_db()
    assert region_for_target({"target_department": department}) == "europe"
