"""The asker's yes (fulltext plan, Phase 3; permissions.md "Modes and
confirmation"): nothing ``external`` runs without an approval, and only the
person who asked can give it, within a day, while the gate still agrees.

A fake tool contributes one ``external`` function whose handler counts its
runs, so every test can say exactly whether it ran.
"""

from __future__ import annotations

import sys
import types
from datetime import timedelta

import pytest
from django.utils import timezone

from tools._framework.agentspec import (
    AgentFunction,
    FunctionError,
    Proposal,
    Result,
)
from tools.agent import activity, approvals, loop, permissions, service, store
from tools.agent.caller import Audience, Caller, Guest, Scope, for_thread
from tools.agent.models import AgentEvent, AgentOrgPolicy, AgentThread
from tools.agent.service import ServiceError

from .conftest import make_user, thread_for

pytestmark = pytest.mark.django_db

RUNS: list[dict] = []
#: What the fake prepare step does next: "ask", "done" or "refuse".
PREPARE = {"next": "ask"}


def fake_prepare(caller, thing):
    if PREPARE["next"] == "done":
        return Result(content="Nothing to do: already there.")
    if PREPARE["next"] == "refuse":
        raise FunctionError("limit_reached", "No requests left today.")
    return Proposal(summary=f"Fetch {thing}", detail="Uses 1 of 25 today.")


def fake_fetch(caller, thing):
    RUNS.append({"user": caller.user.pk, "thing": thing})
    return Result(content=f"Fetched {thing}.")


@pytest.fixture(autouse=True)
def external_function(monkeypatch, settings):
    from tools._framework import services
    from tools.agent import registry

    module = types.ModuleType("fake_external_module")
    module.fake_fetch = fake_fetch
    module.fake_prepare = fake_prepare
    module.FUNCTIONS = (
        AgentFunction(
            name="fakeext_fetch",
            summary="Fetch a thing from outside.",
            description="Fetch a thing from outside Mycelium.",
            parameters={
                "type": "object",
                "properties": {"thing": {"type": "string"}},
                "required": ["thing"],
            },
            handler="fake_external_module:fake_fetch",
            prepare="fake_external_module:fake_prepare",
            risk="external",
            output="instance",
            scopes=("personal", "lab", "department", "project"),
            min_role={},
            core=True,
            activity="Fetching {thing}",
        ),
    )
    monkeypatch.setitem(sys.modules, "fake_external_module", module)
    real = services.agent_contributions
    monkeypatch.setattr(
        services,
        "agent_contributions",
        lambda: [*real(), ("agent", "fake_external_module")],
    )
    registry.reset()
    RUNS.clear()
    PREPARE["next"] = "ask"
    settings.AGENT_MAX_RISK = "external"
    yield
    registry.reset()


@pytest.fixture
def person():
    return make_user("ada")


def _ask(thread, text="get it", user=None):
    caller = for_thread(thread) if user is None else _as(user, thread)
    return service.send(caller, thread, text, start=lambda t: None)


def _as(user, thread):
    return Caller(
        user=user,
        surface="web",
        scope=Scope(thread.scope_kind, thread.scope_object),
        audience=Audience("person"),
        thread_id=thread.pk,
    )


def _card(thread):
    return approvals.open_card(thread)


def _waiting_on_card(thread, scripted, *, thing="paper-1"):
    """A turn that proposes ``fakeext_fetch`` and stops at the card."""
    _ask(thread)
    model = scripted([("fakeext_fetch", {"thing": thing})])
    assert loop.run_turn(thread.pk, port=model) == AgentThread.State.WAITING
    card = _card(thread)
    assert card is not None
    return card


# -- what is offered ---------------------------------------------------------


def test_read_mode_never_offers_or_runs_an_external_function(person, settings):
    settings.AGENT_MAX_RISK = "read"
    caller = for_thread(thread_for(person))
    assert permissions.mode_for(caller) == "read"
    names = {f.name for f, d in permissions.catalog(caller) if permissions.offered(d)}
    assert "fakeext_fetch" not in names
    from tools.agent.registry import registry

    d = permissions.decide(caller, registry().get("fakeext_fetch"), {"thing": "x"})
    assert d.verdict == "deny" and d.code == "risk_off"


def test_ask_mode_offers_it_for_a_yes(person):
    caller = for_thread(thread_for(person))
    mode = permissions.mode_for(caller)
    assert mode == "ask"
    decisions = dict((f.name, d) for f, d in permissions.catalog(caller, mode=mode))
    assert decisions["fakeext_fetch"].verdict == "confirm"
    assert permissions.offered(decisions["fakeext_fetch"])


def test_the_demo_viewer_and_guests_are_never_in_ask_mode(person, settings):
    from apps.demo.world import DOMAIN as DEMO_EMAIL_DOMAIN

    demo = make_user("demo-viewer")
    demo.email = f"viewer@{DEMO_EMAIL_DOMAIN}"
    demo.save(update_fields=["email"])
    assert permissions.mode_for(for_thread(thread_for(demo))) == "read"
    guest = Caller(user=None, surface="discord", guest=Guest("123", "g"))
    assert permissions.mode_for(guest) == "read"


def test_an_org_that_chose_read_only_narrows_it(person):
    from apps.accounts.models import Lab, LabMembership

    lab = Lab.objects.create(name="L", slug="l")
    LabMembership.objects.create(user=person, lab=lab, role="member")
    caller = for_thread(thread_for(person, "lab", lab))
    from tools.agent.registry import registry

    fn = registry().get("fakeext_fetch")
    # A policy row that never chose (""), e.g. created for a guest level.
    policy = AgentOrgPolicy.objects.create(lab=lab, discord_guests="public")
    assert policy.max_risk == ""
    assert permissions.decide(caller, fn, None, mode="ask").verdict == "confirm"
    policy.max_risk = "read"
    policy.save()
    d = permissions.decide(caller, fn, None, mode="ask")
    assert d.verdict == "deny" and d.code == "org_risk"


# -- the card ----------------------------------------------------------------


def test_a_proposed_call_does_not_run_and_the_turn_waits(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    assert RUNS == []
    p = card.payload
    assert p["name"] == "fakeext_fetch" and p["risk"] == "external"
    assert p["summary"] == "Fetch paper-1" and p["detail"] == "Uses 1 of 25 today."
    assert p["asker"] == person.pk
    assert p["label"] == "Fetching paper-1"
    # the call has no result: it waits for the yes
    assert [e.payload["name"] for e in store.pending_calls(thread)] == ["fakeext_fetch"]
    thread.refresh_from_db()
    assert service.waiting_on(thread) == "approval"


def test_the_activity_view_shows_the_card_without_arguments(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    shown = activity.project({"type": "approval", "payload": card.payload})
    assert "args" not in shown["payload"]
    assert shown["payload"]["summary"] == "Fetch paper-1"


def test_yes_from_the_asker_runs_it_once_in_the_next_turn(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    started = []
    out = service.approve(
        for_thread(thread), thread, card.payload["call_id"], True, start=started.append
    )
    assert out == {"status": "started", "approved": True}
    assert started and RUNS == []  # it runs in the turn, not in the request
    loop.run_turn(thread.pk, port=scripted("Here it is."))
    assert RUNS == [{"user": person.pk, "thing": "paper-1"}]
    result = [e for e in store.events(thread) if e.type == "tool_result"][-1]
    assert result.payload["status"] == "ok"
    assert "Fetched paper-1." in result.payload["content"]
    thread.refresh_from_db()
    assert thread.state == AgentThread.State.IDLE


def test_not_now_runs_nothing_and_mylo_is_told(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    service.approve(
        for_thread(thread), thread, card.payload["call_id"], False, start=lambda t: None
    )
    model = scripted("From the abstract only.")
    loop.run_turn(thread.pk, port=model)
    assert RUNS == []
    told = model.requests[0]["messages"][-1]
    assert told["role"] == "tool" and "not now" in told["content"]


def test_nobody_else_may_answer(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    other = make_user("eve")
    with pytest.raises(ServiceError) as err:
        service.approve(
            _as(other, thread),
            thread,
            card.payload["call_id"],
            True,
            start=lambda t: None,
        )
    assert err.value.code == "not_asker"
    assert _card(thread) is not None and RUNS == []


def test_an_expired_card_runs_nothing(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    card.payload["expires_at"] = (timezone.now() - timedelta(minutes=1)).isoformat()
    AgentEvent.objects.filter(pk=card.pk).update(payload=card.payload)
    out = service.approve(
        for_thread(thread), thread, card.payload["call_id"], True, start=lambda t: None
    )
    assert out == {"status": "expired"}
    loop.run_turn(thread.pk, port=scripted("It expired."))
    assert RUNS == []
    declined = [e for e in store.events(thread) if e.type == "tool_result"][-1]
    assert declined.payload["status"] == "declined"
    assert declined.payload["error"]["code"] == "expired"


def test_the_card_lasts_a_day():
    assert approvals.EXPIRES_AFTER == timedelta(hours=24)


def test_a_wrong_call_id_or_an_answered_card_is_refused(person, scripted):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    with pytest.raises(ServiceError) as err:
        service.approve(for_thread(thread), thread, "c999", True, start=lambda t: None)
    assert err.value.code == "not_waiting"
    service.approve(
        for_thread(thread), thread, card.payload["call_id"], False, start=lambda t: None
    )
    with pytest.raises(ServiceError):
        service.approve(
            for_thread(thread),
            thread,
            card.payload["call_id"],
            True,
            start=lambda t: None,
        )
    loop.run_turn(thread.pk, port=scripted("ok"))
    assert RUNS == []


def test_yes_is_decided_again_when_given(person, scripted, settings):
    """The instance turned fetching off between the card and the click."""
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    settings.AGENT_MAX_RISK = "read"
    with pytest.raises(ServiceError) as err:
        service.approve(
            for_thread(thread),
            thread,
            card.payload["call_id"],
            True,
            start=lambda t: None,
        )
    assert err.value.code == "risk_off"
    assert _card(thread) is not None and RUNS == []


def test_yes_is_decided_again_in_the_turn(person, scripted, settings):
    """The yes was given, then the instance turned fetching off before the
    worker ran: the call is refused there, not run."""
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    service.approve(
        for_thread(thread), thread, card.payload["call_id"], True, start=lambda t: None
    )
    settings.AGENT_MAX_RISK = "read"
    loop.run_turn(thread.pk, port=scripted("Could not."))
    assert RUNS == []
    result = [e for e in store.events(thread) if e.type == "tool_result"][-1]
    assert result.payload["status"] == "denied"


def test_a_new_message_instead_declines_the_card(person, scripted):
    thread = thread_for(person)
    _waiting_on_card(thread, scripted)
    out = _ask(thread, "never mind, what about the methods?")
    assert out["status"] == "started"
    model = scripted("Answering the new question.")
    loop.run_turn(thread.pk, port=model)
    assert RUNS == []
    declined = [e for e in store.events(thread) if e.type == "tool_result"][-1]
    assert declined.payload["error"]["code"] == "superseded"


def test_the_demo_viewer_cannot_approve(person, scripted):
    from apps.demo.world import DOMAIN as DEMO_EMAIL_DOMAIN

    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    person.email = f"x@{DEMO_EMAIL_DOMAIN}"
    person.save(update_fields=["email"])
    with pytest.raises(ServiceError) as err:
        service.approve(
            for_thread(thread),
            thread,
            card.payload["call_id"],
            True,
            start=lambda t: None,
        )
    assert err.value.code == "demo_read_only"
    assert RUNS == []


# -- what needs no yes -------------------------------------------------------


def test_prepare_can_settle_it_without_asking(person, scripted):
    PREPARE["next"] = "done"
    thread = thread_for(person)
    _ask(thread)
    loop.run_turn(
        thread.pk, port=scripted([("fakeext_fetch", {"thing": "x"})], "Already there.")
    )
    assert _card(thread) is None and RUNS == []
    result = next(e for e in store.events(thread) if e.type == "tool_result")
    assert result.payload["status"] == "ok"


def test_prepare_refuses_what_a_yes_could_not_do(person, scripted):
    PREPARE["next"] = "refuse"
    thread = thread_for(person)
    _ask(thread)
    loop.run_turn(
        thread.pk,
        port=scripted([("fakeext_fetch", {"thing": "x"})], "No requests left."),
    )
    assert _card(thread) is None and RUNS == []
    result = next(e for e in store.events(thread) if e.type == "tool_result")
    assert result.payload["error"]["code"] == "limit_reached"


def test_one_card_at_a_time(person, scripted):
    thread = thread_for(person)
    _ask(thread)
    loop.run_turn(
        thread.pk,
        port=scripted(
            [("fakeext_fetch", {"thing": "a"}), ("fakeext_fetch", {"thing": "b"})]
        ),
    )
    cards = [e for e in store.events(thread) if e.type == "approval"]
    assert len(cards) == 1 and cards[0].payload["args"] == {"thing": "a"}
    other = [e for e in store.events(thread) if e.type == "tool_result"]
    assert [e.payload["error"]["code"] for e in other] == ["one_approval"]


def test_a_crash_never_runs_an_unapproved_call(person, scripted):
    """A call recorded but left without its card (a crash between the two)
    is refused by the resume, not run."""
    thread = thread_for(person)
    _ask(thread)
    store.append(
        thread,
        "assistant",
        {
            "text": "",
            "tool_calls": [
                {"id": "c1", "name": "fakeext_fetch", "arguments": '{"thing": "x"}'}
            ],
        },
    )
    store.append(
        thread,
        "tool_call",
        {
            "call_id": "c1",
            "name": "fakeext_fetch",
            "args": {"thing": "x"},
            "arguments": '{"thing": "x"}',
        },
    )
    loop.run_turn(thread.pk, port=scripted("Sorry."))
    assert RUNS == []
    result = next(e for e in store.events(thread) if e.type == "tool_result")
    assert result.payload["error"]["code"] == "needs_approval"


def test_the_http_route_takes_only_a_boolean(person, scripted, client):
    thread = thread_for(person)
    card = _waiting_on_card(thread, scripted)
    client.force_login(person)
    url = f"/api/tools/agent/threads/{thread.pk}/approve/"
    bad = client.post(
        url,
        {"call_id": card.payload["call_id"], "approve": "yes"},
        content_type="application/json",
    )
    assert bad.status_code == 400
    from unittest import mock

    with mock.patch.object(service, "start_turn") as start:
        ok = client.post(
            url,
            {"call_id": card.payload["call_id"], "approve": False},
            content_type="application/json",
        )
    assert ok.status_code == 202 and start.called
    assert RUNS == []


# -- the real function: a paper, end to end -----------------------------------


def test_mylo_asks_before_fetching_a_paper_and_fetches_on_yes(
    person, scripted, monkeypatch
):
    # By name only: the agent tool may not import the fulltext tool
    # (tools/_framework boundaries); the function reaches it through the
    # registry like any other contribution.
    from django.apps import apps

    from tools.retrieval.read import ContentItem

    FulltextRequest = apps.get_model("fulltext", "FulltextRequest")

    item = ContentItem.objects.create(
        type="paper",
        source="test",
        external_id="W1",
        metadata={"title": "Cell segmentation at scale", "doi": "10.1/seg"},
    )
    started = []

    def start(user, row, *, via="app"):
        started.append((user.pk, row.pk, via))
        return FulltextRequest.objects.create(
            requester=user,
            content_item=row,
            identifier={"doi": "10.1/seg"},
            status=FulltextRequest.Status.ERROR,
            explanation="No legal copy was found.",
            finished_at=timezone.now(),
        )

    monkeypatch.setattr("tools.fulltext.asking.start", start)
    thread = thread_for(person)
    _ask(thread, "what were their methods?")
    loop.run_turn(
        thread.pk,
        port=scripted([("fulltext_request_paper", {"item": f"item:{item.pk}"})]),
    )
    card = _card(thread)
    assert (
        card.payload["summary"] == "Get the full text of “Cell segmentation at scale”"
    )
    assert started == []
    service.approve(
        for_thread(thread), thread, card.payload["call_id"], True, start=lambda t: None
    )
    loop.run_turn(thread.pk, port=scripted("No copy; from the abstract only."))
    assert started == [(person.pk, item.pk, "mylo")]
    result = [e for e in store.events(thread) if e.type == "tool_result"][-1]
    assert "No legal copy was found." in result.payload["content"]
