"""``api/tools/fulltext/``: who may ask, who may have which copy, the limits,
and the demo's refusal."""

from __future__ import annotations

import tempfile
import uuid

import pytest
from apps.accounts.models import AuditEvent, Lab, LabMembership
from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework.test import APIClient

from tools.fulltext import store, tasks
from tools.fulltext.models import FulltextLimit, FulltextRequest
from tools.retrieval.read import ContentItem

pytestmark = pytest.mark.django_db
API = "/api/tools/fulltext"
Status = FulltextRequest.Status


@pytest.fixture(autouse=True)
def _store(tmp_path):
    with override_settings(
        FULLTEXT_DATA_DIR=str(tmp_path / "store"),
        FULLTEXT_LICENSED_INSTITUTIONS=["fsu.edu"],
    ):
        yield


@pytest.fixture
def sent(monkeypatch):
    """Requests go to a worker; record what was queued instead."""
    out = []
    monkeypatch.setattr(tasks.run_requests, "delay", lambda ids: out.append(ids))
    return out


def make_user(name, email=None, *, verified=True, paid=True):
    from apps.billing.testing import paid_plan

    user = User.objects.create_user(
        username=name, email=email or f"{name}@gmail.com", password="x"
    )
    user.profile.is_verified = verified
    user.profile.save(update_fields=["is_verified"])
    if paid:
        paid_plan(user)
    return user


def client(user) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c


def _pdf() -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as fh:
        fh.write(b"%PDF-1.4 fake")
        return fh.name


def paper(doi="10.1/abc", *, stored=False, licensed=False, original=True):
    item = ContentItem.objects.create(
        type=ContentItem.Type.PAPER,
        source="openalex",
        external_id=doi,
        metadata={"title": "Cell segmentation", "doi": doi},
    )
    doc = None
    if stored:
        doc = store.save(
            {
                "ids": {"doi": doi},
                "document": "# Cell segmentation\n\n## Full text\nBody.",
                "source": "elsevier" if licensed else "pmc",
                "metadata": {"title": "Cell segmentation"},
                "licensed": licensed,
                "chars": 40,
                **({"original": {"path": _pdf(), "kind": "pdf"}} if original else {}),
            }
        )
        if doc.content_item_id is None:
            doc.content_item = item
            doc.save(update_fields=["content_item"])
    return item, doc


# -- asking ------------------------------------------------------------------


def test_signed_out_is_refused():
    item, _ = paper()
    assert APIClient().get(f"{API}/items/{item.pk}/?check=0").status_code in (401, 403)


def test_request_queues_one_per_paper_and_is_audited(sent):
    alice = make_user("alice")
    a, _ = paper("10.1/a")
    b, _ = paper("10.1/b")
    r = client(alice).post(
        f"{API}/requests/", {"content_ids": [str(a.pk), str(b.pk)]}, format="json"
    )
    assert r.status_code == 202, r.content
    rows = FulltextRequest.objects.filter(requester=alice)
    assert rows.count() == 2 and {x.status for x in rows} == {Status.QUEUED}
    assert {str(x.content_item_id) for x in rows} == {str(a.pk), str(b.pk)}
    # The title travels with the identifier, so a wrong DOI cannot fetch
    # another paper.
    assert all(x.identifier.get("title") == "Cell segmentation" for x in rows)
    assert len(sent) == 2
    assert (
        AuditEvent.objects.filter(actor=alice, action="fulltext.request").count() == 2
    )
    assert r.json()["allowance"]["used_today"] == 2


def test_no_slash_post_works(sent):
    alice = make_user("alice")
    a, _ = paper()
    r = client(alice).post(
        f"{API}/requests", {"content_ids": [str(a.pk)]}, format="json"
    )
    assert r.status_code == 202


def test_a_stored_paper_costs_nothing_and_a_running_one_is_reused(sent):
    alice = make_user("alice")
    stored, _ = paper("10.1/s", stored=True)
    fresh, _ = paper("10.1/f")
    c = client(alice)
    r = c.post(
        f"{API}/requests/",
        {"content_ids": [str(stored.pk), str(fresh.pk)]},
        format="json",
    )
    by_id = {x["content_id"]: x for x in r.json()["results"]}
    assert "document" in by_id[str(stored.pk)]
    first = by_id[str(fresh.pk)]["request"]["id"]
    again = c.post(f"{API}/requests/", {"content_ids": [str(fresh.pk)]}, format="json")
    assert again.json()["results"][0]["request"]["id"] == first
    assert FulltextRequest.objects.filter(requester=alice).count() == 1


def test_unverified_and_unentitled_may_not_ask(sent):
    item, _ = paper()
    body = {"content_ids": [str(item.pk)]}
    r = client(make_user("u", verified=False)).post(
        f"{API}/requests/", body, format="json"
    )
    assert r.status_code == 403
    r = client(make_user("free", paid=False)).post(
        f"{API}/requests/", body, format="json"
    )
    assert r.status_code == 403 and r.json()["code"] == "not_entitled"
    assert not FulltextRequest.objects.exists()


def test_billing_off_lets_everyone_verified_ask(sent, billing_off):
    item, _ = paper()
    r = client(make_user("free", paid=False)).post(
        f"{API}/requests/", {"content_ids": [str(item.pk)]}, format="json"
    )
    assert r.status_code == 202


def test_only_papers_in_the_corpus(sent):
    alice = make_user("alice")
    grant = ContentItem.objects.create(
        type=ContentItem.Type.GRANT, source="x", external_id="g", metadata={}
    )
    r = client(alice).post(
        f"{API}/requests/",
        {"content_ids": [str(grant.pk), str(uuid.uuid4())]},
        format="json",
    )
    assert r.status_code == 404 and not FulltextRequest.objects.exists()


def test_a_paper_without_identifiers_is_answered_without_a_request(sent):
    alice = make_user("alice")
    item = ContentItem.objects.create(
        type=ContentItem.Type.PAPER, source="x", external_id="1", metadata={}
    )
    r = client(alice).post(
        f"{API}/requests/", {"content_ids": [str(item.pk)]}, format="json"
    )
    assert r.json()["results"][0]["error"]["code"] == "invalid_identifier"
    assert not FulltextRequest.objects.exists()


# -- limits --------------------------------------------------------------------


def test_the_daily_limit_comes_from_the_instance(sent, settings):
    settings.INSTANCE_LIMITS = {
        **settings.INSTANCE_LIMITS,
        "fulltext_requests_per_person_day": 2,
    }
    alice = make_user("alice")
    items = [paper(f"10.1/{i}")[0] for i in range(3)]
    c = client(alice)
    r = c.post(
        f"{API}/requests/", {"content_ids": [str(i.pk) for i in items]}, format="json"
    )
    assert r.status_code == 429 and r.json()["code"] == "limit_reached"
    assert not FulltextRequest.objects.exists()  # all or nothing
    ok = c.post(
        f"{API}/requests/",
        {"content_ids": [str(i.pk) for i in items[:2]]},
        format="json",
    )
    assert ok.status_code == 202
    assert c.get(f"{API}/limits/").json()["person"]["left_today"] == 0


def test_institution_profile_defaults_to_25(settings):
    from tools.fulltext import limits

    assert limits.person_cap(make_user("alice")) == 25


def test_overrides_person_first_then_most_generous_org(settings):
    from tools.fulltext import limits

    settings.INSTANCE_LIMITS = {
        **settings.INSTANCE_LIMITS,
        "fulltext_requests_per_person_day": 5,
    }
    alice = make_user("alice")
    lab_a = Lab.objects.create(name="A", slug="a")
    lab_b = Lab.objects.create(name="B", slug="b")
    LabMembership.objects.create(user=alice, lab=lab_a, role="member")
    LabMembership.objects.create(user=alice, lab=lab_b, role="member")
    assert limits.person_cap(alice) == 5
    FulltextLimit.objects.create(scope="lab", object_id=str(lab_a.pk), per_day=10)
    FulltextLimit.objects.create(scope="lab", object_id=str(lab_b.pk), per_day=40)
    assert limits.person_cap(alice) == 40
    FulltextLimit.objects.create(
        scope="lab", object_id=str(lab_a.pk) + "x", per_day=None
    )
    assert limits.person_cap(alice) == 40  # someone else's lab
    FulltextLimit.objects.create(scope="user", object_id=str(alice.pk), per_day=1)
    assert limits.person_cap(alice) == 1


def test_the_instance_limit_applies_to_everyone(sent, settings):
    settings.INSTANCE_LIMITS = {
        **settings.INSTANCE_LIMITS,
        "fulltext_requests_per_instance_day": 1,
    }
    a, _ = paper("10.1/a")
    b, _ = paper("10.1/b")
    assert (
        client(make_user("alice"))
        .post(f"{API}/requests/", {"content_ids": [str(a.pk)]}, format="json")
        .status_code
        == 202
    )
    r = client(make_user("bob")).post(
        f"{API}/requests/", {"content_ids": [str(b.pk)]}, format="json"
    )
    assert r.status_code == 429


# -- following and retrying ------------------------------------------------------


def test_requests_are_private_to_their_requester(sent):
    alice, bob = make_user("alice"), make_user("bob")
    item, _ = paper()
    rid = (
        client(alice)
        .post(f"{API}/requests/", {"content_ids": [str(item.pk)]}, format="json")
        .json()["results"][0]["request"]["id"]
    )
    assert client(alice).get(f"{API}/requests/{rid}/").json()["status"] == "queued"
    assert client(bob).get(f"{API}/requests/{rid}/").status_code == 404
    assert client(bob).get(f"{API}/requests/").json()["requests"] == []


def test_retry_only_when_it_can_help_and_it_counts(sent):
    alice = make_user("alice")
    item, _ = paper()
    c = client(alice)
    rid = c.post(
        f"{API}/requests/", {"content_ids": [str(item.pk)]}, format="json"
    ).json()["results"][0]["request"]["id"]
    assert c.post(f"{API}/requests/{rid}/retry/").json()["code"] == "still_running"
    FulltextRequest.objects.filter(pk=rid).update(
        status=Status.ABSTRACT_ONLY, retryable=False, explanation="No open copy."
    )
    assert c.post(f"{API}/requests/{rid}/retry/").json()["code"] == "not_retryable"
    FulltextRequest.objects.filter(pk=rid).update(status=Status.ERROR, retryable=True)
    r = c.post(f"{API}/requests/{rid}/retry")
    assert r.status_code == 202 and r.json()["id"] != rid
    assert FulltextRequest.objects.filter(requester=alice).count() == 2


# -- the item view ----------------------------------------------------------------


def test_item_view_describes_a_stored_paper(sent):
    alice = make_user("alice")
    item, doc = paper(stored=True)
    body = client(alice).get(f"{API}/items/{item.pk}/").json()
    assert body["availability"] == "stored"
    assert body["document"]["id"] == str(doc.pk) and body["document"]["may_read"]
    assert body["allowance"]["per_day"] == 25


def test_item_view_without_checking(sent):
    item, _ = paper()
    body = client(make_user("alice")).get(f"{API}/items/{item.pk}/?check=0").json()
    assert body["availability"] is None and body["document"] is None


# -- D-1: who may have which copy ---------------------------------------------------


def test_open_copies_go_to_any_verified_account():
    _, doc = paper(stored=True)
    c = client(make_user("anyone"))
    assert c.get(f"{API}/documents/{doc.pk}/markdown/").status_code == 200
    r = c.get(f"{API}/documents/{doc.pk}/file/")
    assert r.status_code == 200
    assert r["Content-Disposition"].startswith("attachment")
    assert b"".join(r.streaming_content).startswith(b"%PDF")
    assert not AuditEvent.objects.filter(
        action__startswith="fulltext.licensed"
    ).exists()


def test_licensed_copies_only_at_a_listed_institution():
    _, doc = paper(stored=True, licensed=True)
    outsider = make_user("out", "out@gmail.com")
    r = client(outsider).get(f"{API}/documents/{doc.pk}/file/")
    assert r.status_code == 403 and r.json()["code"] == "licensed_copy"
    assert (
        client(outsider).get(f"{API}/documents/{doc.pk}/markdown/").status_code == 403
    )
    assert (
        AuditEvent.objects.filter(
            actor=outsider, action="fulltext.licensed_refused"
        ).count()
        == 2
    )
    # Metadata is not the licensed content.
    meta = client(outsider).get(f"{API}/documents/{doc.pk}/").json()
    assert meta["licensed"] and meta["may_read"] is False

    member = make_user("in", "in@fsu.edu")
    r = client(member).get(f"{API}/documents/{doc.pk}/file/")
    assert r.status_code == 200
    assert AuditEvent.objects.filter(
        actor=member, action="fulltext.licensed_download"
    ).exists()


def test_a_typed_or_unverified_address_does_not_count():
    _, doc = paper(stored=True, licensed=True)
    unverified = make_user("u", "u@fsu.edu", verified=False)
    assert client(unverified).get(f"{API}/documents/{doc.pk}/file/").status_code == 403
    typed = make_user("t", "t@gmail.com")
    typed.profile.institution = "Florida State University"  # never typed in
    typed.profile.save(update_fields=["institution"])
    assert client(typed).get(f"{API}/documents/{doc.pk}/file/").status_code == 403


def test_listing_by_name_and_an_empty_list():
    _, doc = paper(stored=True, licensed=True)
    member = make_user("in", "in@cs.fsu.edu")
    with override_settings(FULLTEXT_LICENSED_INSTITUTIONS=["Florida State University"]):
        assert client(member).get(f"{API}/documents/{doc.pk}/file/").status_code == 200
    with override_settings(FULLTEXT_LICENSED_INSTITUTIONS=[]):
        assert client(member).get(f"{API}/documents/{doc.pk}/file/").status_code == 403


def test_a_document_with_only_markdown_has_no_file():
    _, doc = paper(stored=True, original=False)
    r = client(make_user("a")).get(f"{API}/documents/{doc.pk}/file/")
    assert r.status_code == 404 and r.json()["code"] == "no_original"


# -- help --------------------------------------------------------------------------


def test_help_lists_topics_and_statuses_from_the_model():
    c = client(make_user("a"))
    assert "statuses" in c.get(f"{API}/help/").json()["topics"]
    text = c.get(f"{API}/help/statuses/").json()["content"]
    for value, _ in Status.choices:
        assert f"`{value}`" in text
    assert c.get(f"{API}/help/nope/").status_code == 404


# -- the public demo ----------------------------------------------------------------


@pytest.fixture
def demo(settings):
    from apps.demo import world as demo_world
    from apps.demo.models import DemoWorld
    from django.core.management import call_command

    settings.DEMO_ENABLED = True
    settings.LLM_MODEL = "test-model"
    call_command("demo", "build", "--no-rank")
    demo_world.forget()
    yield DemoWorld.objects.select_related("viewer").get()
    demo_world.forget()


def test_a_paper_download_is_refused_through_the_demo_door(demo):
    from django.test import Client

    _, doc = paper(stored=True)
    c = Client()
    for path in (
        f"/api/demo/tools/fulltext/documents/{doc.pk}/file/",
        f"/api/demo/tools/fulltext/documents/{doc.pk}/markdown/",
        "/api/demo/tools/fulltext/sources/",
    ):
        response = c.get(path)
        assert response.status_code == 403, path
        assert response.json()["code"] == "demo_read_only"


def test_the_views_refuse_the_demo_viewer_without_the_door(demo):
    _, doc = paper(stored=True)
    c = client(demo.viewer)
    for path in (f"{API}/documents/{doc.pk}/file/", f"{API}/limits/"):
        response = c.get(path)
        assert (
            response.status_code == 403 and response.json()["code"] == "demo_read_only"
        )
