"""The asker's yes before a function that reaches outside Mycelium runs.

A call the gate answers ``confirm`` (risk ``external`` in ``ask`` mode) is not
run. The loop writes an ``approval`` event — the function, what it would do in
one line, the risk, who may answer and until when — and ends the turn
``waiting``; the call stays without a result. The answer is an
``approval_reply``:

* **yes** (:func:`service.approve`, only from the person who asked, within
  :data:`EXPIRES_AFTER`): the next turn runs the call with ``approved=True``,
  which decides every layer of the gate again;
* **not now**, **expired**, or **a new message instead**: the call gets a
  ``declined`` result telling Mylo nothing ran, so it answers from what it has
  and says so.

There is no "always" in this pass: every call is asked about on its own
(docs/plans/mylo-agent/permissions.md, "Modes and confirmation").
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from . import activity, store

#: How long an approval card can be answered.
EXPIRES_AFTER = timedelta(hours=24)

#: What Mylo is told for each way a call ends up not running.
DECLINED = {
    "declined": "The person said not now, so nothing was fetched or sent.",
    "expired": "The person did not answer within a day, so nothing ran.",
    "superseded": "The person sent a new message instead of answering, so nothing ran.",
}
DECLINED_FIX = (
    "Answer from what you already have and say plainly what you could not "
    "check. Offer it again only if the person asks."
)


def card(caller, thread, result: dict) -> dict:
    """The ``approval`` payload for a ``confirm`` result of dispatch."""
    proposal = result.get("proposal") or {}
    name = result.get("name", "")
    args = result.get("args") or {}
    refs = list((thread.settings or {}).get("refs", []))
    from .registry import registry

    fn = registry().get(name)
    return {
        "call_id": result["call_id"],
        "name": name,
        "args": args,
        "risk": fn.risk if fn else "external",
        "label": activity.label(name, args, refs),
        "summary": proposal.get("summary") or (fn.summary if fn else name),
        "detail": proposal.get("detail") or "",
        "asker": caller.user.pk if caller.user is not None else None,
        "expires_at": (timezone.now() + EXPIRES_AFTER).isoformat(),
    }


def _replies(events) -> dict[str, dict]:
    return {
        e.payload.get("call_id"): e.payload
        for e in events
        if e.type == "approval_reply"
    }


def open_card(thread, events=None):
    """The approval still waiting for an answer, or ``None``: the latest
    ``approval`` event whose call has neither a reply nor a result."""
    events = events if events is not None else store.events(thread)
    replies = _replies(events)
    done = {e.payload.get("call_id") for e in events if e.type == "tool_result"}
    for event in reversed(events):
        if event.type != "approval":
            continue
        call_id = event.payload.get("call_id")
        if call_id in replies or call_id in done:
            return None
        return event
    return None


def approved_calls(thread, events=None) -> set[str]:
    """Calls the asker said yes to that have not run yet."""
    events = events if events is not None else store.events(thread)
    done = {e.payload.get("call_id") for e in events if e.type == "tool_result"}
    return {
        call_id
        for call_id, reply in _replies(events).items()
        if reply.get("approved") and call_id not in done
    }


def expired(event, now: datetime | None = None) -> bool:
    raw = (event.payload or {}).get("expires_at")
    if not raw:
        return True
    try:
        until = datetime.fromisoformat(str(raw))
    except ValueError:
        return True
    if timezone.is_naive(until):
        until = timezone.make_aware(until)
    return (now or timezone.now()) >= until


def answer(thread, event, *, approved: bool, by, reason: str = "") -> None:
    """Write the reply; a "no" of any kind also gives the call its result so
    the next turn tells Mylo nothing ran. The caller holds the decision about
    who may answer (``service.approve``)."""
    payload = event.payload or {}
    reason = "approved" if approved else (reason or "declined")
    store.append(
        thread,
        "approval_reply",
        {
            "call_id": payload.get("call_id"),
            "approved": bool(approved),
            "reason": reason,
            "by": getattr(by, "pk", by),
        },
    )
    if approved:
        return
    store.append(
        thread,
        "tool_result",
        {
            "call_id": payload.get("call_id"),
            "name": payload.get("name"),
            "status": "declined",
            "error": {
                "code": reason,
                "detail": DECLINED.get(reason, DECLINED["declined"]),
                "fix": DECLINED_FIX,
            },
        },
    )
