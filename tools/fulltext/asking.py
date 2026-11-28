"""Asking for a paper: who may, what is asked for, and starting the request.

Shared by the API (the app's Get full text button) and Mylo's
``fulltext_request_paper``, so both refuse for the same reasons, count
against the same daily limit (:mod:`.limits`), and leave the same audit row.
"""

from __future__ import annotations

from . import access, limits, read, service
from .models import FulltextRequest

ACTIVE = (FulltextRequest.Status.QUEUED, FulltextRequest.Status.RUNNING)


class NotAllowed(Exception):
    """Why this person cannot ask: ``code``, ``detail``, ``fix`` and extras
    (``allowance`` for the daily limit)."""

    def __init__(self, code: str, detail: str, fix: str = "", **extra) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.fix = fix
        self.extra = extra


def ids_of(item) -> dict:
    """What a request asks for: the item's identifiers, plus its title so a
    wrong identifier stops as ``identifier_mismatch`` instead of fetching
    another paper."""
    md = item.metadata or {}
    ids = {k: md.get(k) for k in ("doi", "pmid", "pmcid", "arxiv") if md.get(k)}
    if ids and md.get("title"):
        ids["title"] = md["title"]
    return ids


def check_person(user) -> None:
    """Verified, entitled, not the demo; or :class:`NotAllowed`."""
    if user is None or not getattr(user, "is_authenticated", False):
        raise NotAllowed("no_account", "Asking for papers needs an account.")
    if access.is_demo(user):
        raise NotAllowed(
            access.DEMO,
            "This is a demo, so papers can't be fetched or downloaded here.",
            "Sign up to do this in a workspace of your own.",
        )
    from apps.accounts.permissions import user_email_verified

    if not user_email_verified(user):
        raise NotAllowed(
            "email_unverified",
            "Asking for papers needs a verified email address.",
            "Verify your address from your account settings.",
        )
    if not access.entitled(user):
        raise NotAllowed(
            access.NOT_ENTITLED,
            "Fetching full text isn't part of your plan.",
            "See your plan in account settings.",
        )


def running_for(user, item) -> FulltextRequest | None:
    return FulltextRequest.objects.filter(
        requester=user, content_item=item, status__in=ACTIVE
    ).first()


def check_limit(user, wanted: int = 1) -> None:
    refusal = limits.refusal(user, wanted)
    if refusal is not None:
        raise NotAllowed(**refusal)


def start(user, item, *, via: str = "app") -> FulltextRequest:
    """Start one request in the background and audit it. The checks above
    are the caller's to make first."""
    from apps.accounts.services import record_audit_event

    [row] = service.request(
        [ids_of(item)], requester=user, content_item=item, background=True
    )
    record_audit_event(
        actor=user,
        action="fulltext.request",
        target_type="content_item",
        target_id=str(item.pk),
        metadata={"request": str(row.pk), "via": via},
    )
    return row


def stored(item):
    return read.document(item)
