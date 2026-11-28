"""Fetch / Not now in Discord (fulltext plan, Phase 3): only the person who
asked can see or answer the card, and the answer continues the same turn.

The bot's half (the ephemeral Review, the buttons) is in
``mylo/tests/test_chat_cog.py``; here is what the surface decides.
"""

from __future__ import annotations

import pytest

from tools.agent import approvals, loop, store
from tools.agent.models import AgentDiscordTurn, AgentThread
from tools.agent.surfaces import discord as surface

from .test_approvals import RUNS, external_function  # noqa: F401 (fixture)
from .test_discord_surface import GUILD, _discord, ask, link  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def server(world):
    from apps.integrations.testing import bind
    from apps.integrations.tests.base import grant_bot_server

    grant_bot_server(world.lab)
    world.binding = bind(lab=world.lab, guild_id=GUILD, guild_name="Imaging HQ")
    world.member_id = link(world.member, "100")
    world.admin_id = link(world.admin, "101")
    return world


def _carded(server, scripted):
    handle = ask(server.member_id, text="get the paper")
    thread = AgentThread.objects.get(pk=handle.thread_id)
    model = scripted([("fakeext_fetch", {"thing": "paper-1"})])
    assert loop.run_turn(thread.pk, port=model) == AgentThread.State.WAITING
    return handle, thread


def test_the_turn_reports_a_card_without_its_arguments(server, scripted):
    handle, _ = _carded(server, scripted)
    res = surface.result(handle)
    assert res["state"] == "approval"
    assert res["approval"]["summary"] == "Fetch paper-1"
    assert "args" not in res["approval"]


def test_only_the_asker_sees_the_card(server, scripted):
    handle, _ = _carded(server, scripted)
    card = surface.approval_card(handle.turn_id, discord_user_id=server.member_id)
    assert card["summary"] == "Fetch paper-1" and "args" not in card
    other = surface.approval_card(handle.turn_id, discord_user_id=server.admin_id)
    assert isinstance(other, surface.Refusal) and other.code == "not_asker"


def test_someone_elses_fetch_is_refused_and_nothing_runs(server, scripted):
    handle, thread = _carded(server, scripted)
    out = surface.approve(
        handle.turn_id,
        discord_user_id=server.admin_id,
        yes=True,
        start=lambda t: None,
    )
    assert isinstance(out, surface.Refusal) and out.code == "not_asker"
    assert approvals.open_card(thread) is not None and RUNS == []


def test_the_askers_fetch_continues_the_same_turn(server, scripted):
    handle, thread = _carded(server, scripted)
    out = surface.approve(
        handle.turn_id,
        discord_user_id=server.member_id,
        yes=True,
        start=lambda t: None,
    )
    assert isinstance(out, surface.Handle) and out.turn_id == handle.turn_id
    turn = AgentDiscordTurn.objects.get(pk=handle.turn_id)
    assert turn.state == AgentDiscordTurn.State.PENDING
    loop.run_turn(thread.pk, port=scripted("Here are the methods."))
    assert [r["thing"] for r in RUNS] == ["paper-1"]
    res = surface.result(out)
    assert res["state"] == "answered" and res["text"] == "Here are the methods."
    # the click is not a slow answer: no ping
    assert not surface.ping_due(out)


def test_a_second_click_is_told_it_was_answered(server, scripted):
    handle, _ = _carded(server, scripted)
    surface.approve(
        handle.turn_id,
        discord_user_id=server.member_id,
        yes=False,
        start=lambda t: None,
    )
    again = surface.approve(
        handle.turn_id,
        discord_user_id=server.member_id,
        yes=True,
        start=lambda t: None,
    )
    assert isinstance(again, surface.Refusal) and again.code == "not_waiting"
    assert RUNS == []


def test_an_unlinked_asker_cannot_answer(server, scripted):
    from apps.integrations.models import DiscordIdentity

    handle, thread = _carded(server, scripted)
    DiscordIdentity.objects.filter(discord_user_id=server.member_id).delete()
    from apps.integrations.tests.base import clear_discord_cache

    clear_discord_cache()
    out = surface.approve(
        handle.turn_id,
        discord_user_id=server.member_id,
        yes=True,
        start=lambda t: None,
    )
    assert isinstance(out, surface.Refusal)
    assert approvals.open_card(thread) is not None and RUNS == []
    assert store.pending_calls(thread)
