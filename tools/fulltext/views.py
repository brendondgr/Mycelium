"""``api/tools/fulltext/``: check, request, follow, read and download papers.

Every route needs a signed-in account (the API default); asking for papers
also needs a verified address and, when billing is enforced, the ``fulltext``
feature. Licensed copies follow :mod:`.access`; daily limits :mod:`.limits`.
The public demo is refused here as well as at its door
(``apps.demo.middleware.ALWAYS_REFUSED``), so a route added later is closed
in the demo even if the door's list is not updated.
"""

from __future__ import annotations

import re
import uuid

from django.http import FileResponse
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from . import access, limits, read, service
from . import help as helpdoc
from .models import FulltextRequest

#: Most papers one ``check/`` or ``requests/`` call may name.
BATCH_MAX = 20
ACTIVE = (FulltextRequest.Status.QUEUED, FulltextRequest.Status.RUNNING)


class Refused(APIException):
    """A refusal with a machine code, a sentence, and what to do instead."""

    def __init__(self, status: int, code: str, detail: str, fix: str = "", **extra):
        self.status_code = status
        super().__init__({"code": code, "detail": detail, "fix": fix, **extra})


def _not_found(what: str = "paper") -> Refused:
    return Refused(404, "not_found", f"No such {what}.")


class _Base(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if access.is_demo(request.user):
            raise Refused(
                403,
                access.DEMO,
                "This is a demo, so papers can't be fetched or downloaded here.",
                "Sign up to do this in a workspace of your own.",
            )

    def may_ask(self, request) -> None:
        """Verified and entitled, or refused."""
        from apps.accounts.permissions import require_verified_email

        require_verified_email(request.user)
        if not access.entitled(request.user):
            raise Refused(
                403,
                access.NOT_ENTITLED,
                "Fetching full text isn't part of your plan.",
                "See your plan in account settings.",
            )


# --------------------------------------------------------------------------- #
# Shapes
# --------------------------------------------------------------------------- #


def _paper(content_id):
    from tools.retrieval.read import ContentItem

    try:
        key = uuid.UUID(str(content_id))
    except ValueError:
        return None
    return ContentItem.objects.filter(pk=key, type=ContentItem.Type.PAPER).first()


def _document_json(doc: read.Document, user) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "doi": doc.doi,
        "pmid": doc.pmid,
        "pmcid": doc.pmcid,
        "arxiv_id": doc.arxiv_id,
        "source": doc.source,
        "source_url": doc.source_url,
        "licensed": doc.licensed,
        "chars": doc.chars,
        "original_kind": doc.original_kind,
        "has_original": bool(doc.original_path and doc.original_path.exists()),
        "content_id": doc.content_item_id,
        "fetched_at": doc.fetched_at.isoformat(),
        "may_read": access.may_read(user, doc),
    }


def _request_json(row: FulltextRequest) -> dict:
    return {
        "id": str(row.pk),
        "content_id": str(row.content_item_id) if row.content_item_id else None,
        "identifier": row.identifier,
        "status": row.status,
        "finished": row.finished,
        "explanation": row.explanation,
        "retryable": row.retryable,
        "next_steps": row.next_steps,
        "document_id": str(row.document_id) if row.document_id else None,
        "created_at": row.created_at.isoformat(),
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


def _ids_of(item) -> dict:
    """What a request asks for: the item's identifiers, plus its title so a
    wrong identifier stops as ``identifier_mismatch`` instead of fetching
    another paper."""
    md = item.metadata or {}
    ids = {k: md.get(k) for k in ("doi", "pmid", "pmcid", "arxiv") if md.get(k)}
    if ids and md.get("title"):
        ids["title"] = md["title"]
    return ids


def _own_request(request, request_id) -> FulltextRequest:
    try:
        key = uuid.UUID(str(request_id))
    except ValueError:
        raise _not_found("request") from None
    row = FulltextRequest.objects.filter(pk=key, requester=request.user).first()
    if row is None:
        raise _not_found("request")
    return row


def _readable_document(request, document_id) -> read.Document:
    """The stored document, if this person may have its text; audited when the
    licence refuses them."""
    try:
        doc = read.document_by_id(uuid.UUID(str(document_id)))
    except ValueError:
        doc = None
    if doc is None:
        raise _not_found("document")
    if not access.may_read(request.user, doc):
        _audit(request.user, "fulltext.licensed_refused", doc)
        raise Refused(
            403,
            access.LICENSED,
            "This copy came through a publisher subscription, so only accounts "
            "verified at a subscribing institution may have it.",
            "Verify an address at a subscribing institution, or look for an "
            "open-access copy.",
        )
    return doc


def _audit(user, action: str, doc: read.Document, **meta) -> None:
    from apps.accounts.services import record_audit_event

    record_audit_event(
        actor=user,
        action=action,
        target_type="fulltext_document",
        target_id=doc.id,
        metadata={"licensed": doc.licensed, "source": doc.source, **meta},
    )


def _start(request, item) -> FulltextRequest:
    from apps.accounts.services import record_audit_event

    [row] = service.request(
        [_ids_of(item)], requester=request.user, content_item=item, background=True
    )
    record_audit_event(
        actor=request.user,
        action="fulltext.request",
        target_type="content_item",
        target_id=str(item.pk),
        metadata={"request": str(row.pk)},
    )
    return row


# --------------------------------------------------------------------------- #
# Views
# --------------------------------------------------------------------------- #


class SourcesView(_Base):
    def get(self, request):
        return Response({"sources": service.sources()})


class LimitsView(_Base):
    def get(self, request):
        return Response(
            {
                "person": limits.for_person(request.user).as_dict(),
                "instance": limits.for_instance().as_dict(),
            }
        )


class ItemView(_Base):
    """Everything the app's Full text control needs for one corpus paper."""

    def get(self, request, content_id):
        item = _paper(content_id)
        if item is None:
            raise _not_found()
        doc = read.document(item)
        latest = (
            FulltextRequest.objects.filter(requester=request.user, content_item=item)
            .order_by("-created_at")
            .first()
        )
        if doc is not None:
            state = {
                "availability": service.STORED,
                "explanation": f"Already retrieved from {doc.source}.",
            }
        elif request.query_params.get("check", "1") in ("0", "false"):
            state = {"availability": None, "explanation": ""}
        else:
            state = read.availability(item)
        return Response(
            {
                "content_id": str(item.pk),
                "availability": state.get("availability"),
                "explanation": state.get("explanation", ""),
                "document": _document_json(doc, request.user) if doc else None,
                "request": _request_json(latest) if latest else None,
                "allowance": limits.for_person(request.user).as_dict(),
            }
        )


class CheckView(_Base):
    """Can these papers be had? Fetches no full text."""

    def post(self, request):
        content_ids = list(request.data.get("content_ids") or [])
        identifiers = list(request.data.get("identifiers") or [])
        if not content_ids and not identifiers:
            raise Refused(400, "nothing_asked", "Send content_ids or identifiers.")
        if len(content_ids) + len(identifiers) > BATCH_MAX:
            raise Refused(413, "too_many", f"At most {BATCH_MAX} papers per call.")
        results = []
        for cid in content_ids:
            item = _paper(cid)
            if item is None:
                results.append({"content_id": str(cid), "availability": "not_found"})
                continue
            results.append({"content_id": str(item.pk), **read.availability(item)})
        if identifiers:
            results.extend(service.check(identifiers))
        return Response({"results": results})


class RequestsView(_Base):
    def get(self, request):
        rows = FulltextRequest.objects.filter(requester=request.user).order_by(
            "-created_at"
        )[:50]
        return Response({"requests": [_request_json(r) for r in rows]})

    def post(self, request):
        self.may_ask(request)
        raw = request.data.get("content_ids")
        if not isinstance(raw, list) or not raw:
            raise Refused(400, "nothing_asked", "Send content_ids: a list of papers.")
        content_ids = list(dict.fromkeys(str(c) for c in raw))
        if len(content_ids) > BATCH_MAX:
            raise Refused(413, "too_many", f"At most {BATCH_MAX} papers per call.")
        items = [(cid, _paper(cid)) for cid in content_ids]
        missing = [cid for cid, item in items if item is None]
        if missing:
            raise Refused(
                404, "not_found", "Not papers in the corpus.", missing=missing
            )

        results, to_fetch = [], []
        for _cid, item in items:
            doc = read.document(item)
            if doc is not None:
                results.append(
                    {
                        "content_id": str(item.pk),
                        "document": _document_json(doc, request.user),
                    }
                )
                continue
            running = FulltextRequest.objects.filter(
                requester=request.user, content_item=item, status__in=ACTIVE
            ).first()
            if running is not None:
                results.append(
                    {"content_id": str(item.pk), "request": _request_json(running)}
                )
                continue
            if not _ids_of(item):
                results.append(
                    {
                        "content_id": str(item.pk),
                        "error": {
                            "code": "invalid_identifier",
                            "detail": "The paper has no DOI, PMID, PMCID or arXiv id.",
                        },
                    }
                )
                continue
            to_fetch.append(item)

        refusal = limits.refusal(request.user, len(to_fetch))
        if refusal is not None:
            raise Refused(429, **refusal)
        for item in to_fetch:
            results.append(
                {
                    "content_id": str(item.pk),
                    "request": _request_json(_start(request, item)),
                }
            )
        return Response(
            {
                "results": results,
                "allowance": limits.for_person(request.user).as_dict(),
            },
            status=202,
        )


class RequestView(_Base):
    def get(self, request, request_id):
        return Response(_request_json(_own_request(request, request_id)))


class RetryView(_Base):
    """Ask again for a request that failed for a reason that may pass. A retry
    is a new request, so it counts against the limit like any other."""

    def post(self, request, request_id):
        self.may_ask(request)
        row = _own_request(request, request_id)
        if not row.finished:
            raise Refused(409, "still_running", "This request is still running.")
        if row.status == FulltextRequest.Status.FULL_TEXT:
            raise Refused(409, "already_stored", "This request already succeeded.")
        if not row.retryable:
            raise Refused(
                409,
                "not_retryable",
                "Asking again would give the same answer.",
                row.explanation,
            )
        if row.content_item is None:
            raise Refused(409, "no_paper", "This request is not for a corpus paper.")
        refusal = limits.refusal(request.user, 1)
        if refusal is not None:
            raise Refused(429, **refusal)
        return Response(_request_json(_start(request, row.content_item)), status=202)


class DocumentView(_Base):
    def get(self, request, document_id):
        try:
            doc = read.document_by_id(uuid.UUID(str(document_id)))
        except ValueError:
            doc = None
        if doc is None:
            raise _not_found("document")
        return Response(_document_json(doc, request.user))


class DocumentMarkdownView(_Base):
    def get(self, request, document_id):
        doc = _readable_document(request, document_id)
        if doc.licensed:
            _audit(request.user, "fulltext.licensed_read", doc)
        return Response(
            {
                "document": _document_json(doc, request.user),
                "markdown": doc.markdown_path.read_text(encoding="utf-8"),
            }
        )


_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_EXT = {"pdf": "pdf", "xml": "xml", "jats": "xml", "html": "html"}


def _filename(doc: read.Document) -> str:
    stem = doc.doi or doc.pmcid or doc.pmid or doc.arxiv_id or doc.id
    ext = _EXT.get((doc.original_kind or "").lower(), "bin")
    return f"{_UNSAFE.sub('_', stem).strip('_')[:120] or doc.id}.{ext}"


class DocumentFileView(_Base):
    """The original, as an attachment, never inline."""

    def get(self, request, document_id):
        doc = _readable_document(request, document_id)
        path = doc.original_path
        if path is None or not path.exists():
            raise Refused(
                404, "no_original", "Only the markdown of this paper is stored."
            )
        if doc.licensed:
            _audit(request.user, "fulltext.licensed_download", doc)
        response = FileResponse(
            path.open("rb"), as_attachment=True, filename=_filename(doc)
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class HelpView(_Base):
    def get(self, request, topic=None):
        topics = helpdoc.topics()
        if topic is None:
            return Response({"content": helpdoc.OVERVIEW, "topics": sorted(topics)})
        if topic not in topics:
            raise Refused(
                404, "not_found", f"No help topic {topic!r}.", topics=sorted(topics)
            )
        return Response({"topic": topic, "content": topics[topic]})
