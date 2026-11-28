"""What the fulltext tool gives the Mylo agent: whether a paper's full text is
stored or within reach, reading or searching a stored one, and — only after
the person who asked says yes — fetching one.

Declared with ``tools._framework.agentspec`` only; this module never imports
the agent tool, so either can be disabled without the other.
``fulltext_request_paper`` is risk ``external``: it spends the operator's
publisher quota and the person's daily allowance, so the agent's gate turns
each call into an approval card ("Get the full text of …?  Fetch / Not now"),
and it runs only on a yes. Its ``prepare`` step settles everything that does
not need a yes first (already stored, already being fetched, no identifiers,
the limit spent), so nobody is asked a question whose yes would fail. It is
never offered to a guest or the public demo's viewer, and refuses them itself
too (fulltext plan, D-2 and D-4).

Paper text is untrusted (it came from outside), and it is line-numbered so an
answer can cite ``#n:120`` or ``#n §Methods``. A paper read under the
instance's subscription (``licensed``) is shown no wider than a lab, and
only to someone verified at a subscribing institution (``access``); an open
paper may be shown anywhere the item may.
"""

from __future__ import annotations

import re
import time
import uuid

from tools._framework.agentspec import (
    AgentFunction,
    FunctionError,
    Proposal,
    RefInfo,
    RefKind,
    Result,
    width_rank,
)

ALL = ("personal", "lab", "department", "project")
H = "tools.fulltext.agent"
#: Lines shown per read.
WINDOW = 160
#: Characters per line before it is cut (very long paragraphs).
LINE_CHARS = 1200
#: How long a fetch Mylo started is waited for before the turn goes on (most
#: open-access papers arrive in well under this), and how often it is looked at.
WAIT_SECONDS = 45
POLL_SECONDS = 2
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


def _f(
    name,
    activity,
    summary,
    description,
    handler,
    *,
    params,
    required=(),
    output,
    guest="public",
):
    return AgentFunction(
        name=name,
        activity=activity,
        summary=summary,
        description=description,
        parameters={"type": "object", "properties": params, "required": list(required)},
        handler=f"{H}:{handler}",
        risk="read",
        output=output,
        scopes=ALL,
        min_role={},
        guest=guest,
    )


def _ref(kind: str, description: str) -> dict:
    return {"type": "string", "description": description, "x-ref": kind}


_ITEM = _ref("item", "The paper: #n or item:<uuid>.")
_DOC = _ref("doc", "A stored full text: #n or doc:<id> (instead of item).")

FUNCTIONS = (
    _f(
        "fulltext_availability",
        "Checking whether {item} has full text",
        "Is a paper's full text stored, or within legal reach?",
        "Whether Mycelium already holds the full text of a paper, or could get a legal "
        "copy (open access, or the instance's publisher keys). Nothing is fetched.",
        "fulltext_availability",
        params={"item": _ITEM},
        required=("item",),
        output="instance",
    ),
    _f(
        "fulltext_read_paper",
        "Reading the paper",
        "Read a stored paper's full text, by line or section.",
        "Read the stored full text of a paper, line-numbered, from a line offset or "
        "from a named section (e.g. 'Methods'). Without either, shows the section list "
        f"and the first {WINDOW} lines. Cite as #n:line or #n §Section.",
        "fulltext_read_paper",
        params={
            "item": _ITEM,
            "document": _DOC,
            "offset": {"type": "integer"},
            "section": {"type": "string"},
        },
        output="lab",
    ),
    _f(
        "fulltext_search_paper",
        "Searching the paper for “{query}”",
        "Find where a stored paper says something.",
        "Search the stored full text of one paper for words; returns matching lines "
        "with their line numbers and sections, to read further with "
        "fulltext_read_paper.",
        "fulltext_search_paper",
        params={"item": _ITEM, "document": _DOC, "query": {"type": "string"}},
        required=("query",),
        output="lab",
    ),
)

FUNCTIONS += (
    AgentFunction(
        name="fulltext_request_paper",
        activity="Getting the full text of {item}",
        summary="Fetch a paper's full text (asks the person first).",
        description="Fetch the full text of a paper Mycelium does not hold yet, "
        "from a legal copy (open access, or the instance's publisher keys). The "
        "person is asked first and nothing happens without their yes; it uses one "
        "of their daily paper requests. Use it when the abstract cannot answer "
        "what was asked and fulltext_availability says a copy can be had. If they "
        "say not now, answer from what you have and say so.",
        parameters={
            "type": "object",
            "properties": {"item": _ITEM},
            "required": ["item"],
        },
        handler=f"{H}:fulltext_request_paper",
        prepare=f"{H}:prepare_request_paper",
        risk="external",
        output="instance",
        scopes=ALL,
        min_role={},
        guest=None,
    ),
    _f(
        "fulltext_request_status",
        "Checking a paper request",
        "Where the person's paper requests stand.",
        "Where the person's own full-text requests stand: for one paper (item), or "
        "their latest ten. Says whether each was stored, is still running, or why "
        "it failed.",
        "fulltext_request_status",
        params={"item": _ITEM},
        output="person",
        guest=None,
    ),
    _f(
        "fulltext_sources",
        "Checking where papers can come from",
        "Which sources this Mycelium can fetch papers from.",
        "Which full-text sources this instance can use (open-access archives, and "
        "the publishers it holds keys for), and why any are off. No paper is "
        "fetched.",
        "fulltext_sources",
        params={},
        output="instance",
    ),
    _f(
        "fulltext_stored",
        "Looking at the papers already stored here",
        "Papers already stored for this person, lab or project.",
        "Papers whose full text Mycelium already holds because someone here asked "
        "for it: the person's own (a personal thread), or anyone in this lab or "
        "project's lab. Read one with fulltext_read_paper.",
        "fulltext_stored",
        params={"query": {"type": "string", "description": "Words in the title."}},
        output="lab",
        guest=None,
    ),
)

REFS = (RefKind("doc", f"{H}:resolve_doc", None, "A paper's stored full text."),)


# --------------------------------------------------------------------------- #
# References
# --------------------------------------------------------------------------- #


def _doc_info(doc) -> RefInfo:
    title = doc.title or doc.doi or doc.pmcid or doc.arxiv_id or doc.id
    return RefInfo(
        kind="doc",
        key=doc.id,
        title=f"[full text] {str(title)[:180]}",
        card=f"{doc.source} · {doc.chars} chars"
        + (" · subscription" if doc.licensed else ""),
        output="lab" if doc.licensed else "instance",
        read_with="fulltext_read_paper(document='{ref}')",
        untrusted=True,
    )


def resolve_doc(caller, key):
    from . import read

    doc = read.document_by_id(uuid.UUID(str(key)))
    return _doc_info(doc) if doc else None


def _key(token) -> str:
    return str(token).split(":", 1)[1] if ":" in str(token) else str(token)


def _item(token):
    from tools.retrieval.read import ContentItem

    row = ContentItem.objects.filter(pk=_key(token)).first()
    if row is None:
        raise FunctionError("not_found", "That item is no longer in the corpus.")
    return row


def _doc(caller, item=None, document=None):
    """The stored document asked for, cleared for this audience."""
    from . import read

    if document:
        doc = read.document_by_id(uuid.UUID(_key(document)))
    elif item:
        doc = read.document(_item(item))
    else:
        raise FunctionError("need_paper", "Which paper?", "Pass item='#n'.")
    if doc is None:
        raise FunctionError(
            "not_stored",
            "Mycelium does not hold this paper's full text.",
            "Check fulltext_availability; work from the abstract "
            "(corpus_item) meanwhile.",
        )
    info = _doc_info(doc)
    if width_rank(info.output) < width_rank(caller.audience.width):
        raise FunctionError(
            "audience",
            "This paper was read under the instance's "
            "subscription and can't be quoted to everyone here.",
            "Ask me in a DM.",
        )
    if doc.licensed and not _may_read_licensed(caller):
        raise FunctionError(
            "licensed_copy",
            "This paper came through the instance's publisher subscription, and "
            "only people verified at a subscribing institution may read it.",
            "Answer from the abstract (corpus_item) and say the full text is "
            "a subscription copy.",
        )
    return doc, info


def _may_read_licensed(caller) -> bool:
    """D-1: a subscription copy is read only to someone who could download it;
    never to a guest or the public demo's viewer (D-4)."""
    from . import access

    user = getattr(caller, "user", None)
    if user is None or access.is_demo(user):
        return False
    return access.placed_at_licensed_institution(user)


def _lines(doc) -> list[str]:
    try:
        return doc.markdown_path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as exc:
        raise FunctionError(
            "not_stored",
            "The stored file for this paper is missing.",
            "Tell the person; the operator can re-fetch it.",
        ) from exc


def _sections(lines: list[str]) -> list[tuple[int, int, str]]:
    """``(line number, level, title)`` for every markdown heading (1-based)."""
    out = []
    for n, line in enumerate(lines, 1):
        m = _HEADING.match(line)
        if m:
            out.append((n, len(m.group(1)), m.group(2).strip("# ").strip()))
    return out


def _section_at(sections, n: int) -> str:
    title = ""
    for start, _, name in sections:
        if start > n:
            break
        title = name
    return title


def _numbered(lines, start: int, stop: int) -> str:
    out = []
    for n in range(start, min(stop, len(lines)) + 1):
        text = lines[n - 1]
        if len(text) > LINE_CHARS:
            text = text[:LINE_CHARS] + " …"
        out.append(f"{n:>5}| {text}")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Handlers
# --------------------------------------------------------------------------- #


def fulltext_availability(caller, item):
    from . import read

    row = _item(item)
    found = read.availability(row)
    state = found.get("availability", "unknown")
    lines = [f"Full text: {state}"]
    if found.get("explanation"):
        lines.append(str(found["explanation"]))
    refs = []
    if state == "stored" and found.get("document"):
        doc = read.document_by_id(uuid.UUID(str(found["document"])))
        if doc is not None:
            info = _doc_info(doc)
            refs.append(info)
            lines.append(
                f"Read it with fulltext_read_paper(document='{{ref:{info.ref}}}')."
            )
    elif state not in ("stored", "invalid_identifier", "not_found", "unavailable"):
        lines.append(
            "It is not stored yet. If the abstract can't answer the question and "
            "fulltext_request_paper is offered to you, call it: the person is "
            "asked whether to fetch it. Otherwise they can ask for it from the "
            "paper in the app."
        )
    return Result(content="\n".join(lines), refs=refs)


def fulltext_read_paper(caller, item=None, document=None, offset=None, section=None):
    doc, info = _doc(caller, item, document)
    lines = _lines(doc)
    sections = _sections(lines)
    total = len(lines)
    head = f"{{ref:{info.ref}}} {doc.title or 'paper'} — {total} lines"
    if section:
        want = str(section).casefold().strip()
        match = next((s for s in sections if s[2].casefold() == want), None) or next(
            (s for s in sections if want in s[2].casefold()), None
        )
        if match is None:
            names = "; ".join(s[2] for s in sections[:40]) or "(no headings)"
            raise FunctionError(
                "no_section", f"No section called “{section}”.", f"Sections: {names}"
            )
        start, level, name = match
        end = next(
            (s[0] - 1 for s in sections if s[0] > start and s[1] <= level), total
        )
        end = min(end, start + WINDOW - 1)
        body = _numbered(lines, start, end)
        more = (
            f"\nMore of §{name}: fulltext_read_paper(document='{{ref:{info.ref}}}', "
            f"offset={end + 1})"
            if end < total
            else ""
        )
        return Result(
            content=f"{head}\n§{name}, lines {start}–{end}:\n{body}{more}",
            refs=[info],
            untrusted=True,
        )
    start = max(1, int(offset or 1))
    if start > total:
        raise FunctionError(
            "past_end", f"The paper has {total} lines.", "Use a smaller offset."
        )
    end = min(total, start + WINDOW - 1)
    toc = ""
    if not offset and sections:
        toc = "Sections: " + "; ".join(
            f"{name} (line {n})" for n, _, name in sections[:40]
        )
        toc += "\n"
    body = _numbered(lines, start, end)
    more = (
        f"\nNext: fulltext_read_paper(document='{{ref:{info.ref}}}', offset={end + 1})"
        if end < total
        else ""
    )
    return Result(
        content=f"{head}\n{toc}Lines {start}–{end}:\n{body}{more}",
        refs=[info],
        untrusted=True,
    )


def fulltext_search_paper(caller, query, item=None, document=None):
    doc, info = _doc(caller, item, document)
    words = [w for w in re.findall(r"\w+", str(query).casefold()) if len(w) > 1]
    if not words:
        raise FunctionError("bad_query", "Give some words to look for.")
    lines = _lines(doc)
    sections = _sections(lines)
    phrase = " ".join(words)
    scored = []
    for n, line in enumerate(lines, 1):
        low = line.casefold()
        hits = sum(1 for w in words if w in low)
        if hits:
            scored.append((-(hits + (2 if phrase in low else 0)), n))
    if not scored:
        return Result(
            content=f"{{ref:{info.ref}}}: nothing matches “{query}”.",
            refs=[info],
            untrusted=True,
        )
    best = sorted(scored)[:20]
    out = [
        f"{{ref:{info.ref}}}: {len(scored)} lines match “{query}”; the best "
        f"{len(best)}, in reading order:"
    ]
    for _, n in sorted(best, key=lambda pair: pair[1]):
        text = lines[n - 1]
        if len(text) > 400:
            text = text[:400] + " …"
        where = _section_at(sections, n)
        out.append(f"{n:>5}| {text}" + (f"   (§{where})" if where else ""))
    out.append(
        f"Read around a line with fulltext_read_paper(document='{{ref:{info.ref}}}', "
        "offset=<line>)."
    )
    return Result(content="\n".join(out), refs=[info], untrusted=True)


# --------------------------------------------------------------------------- #
# Fetching (risk external: runs only after the asker's yes)
# --------------------------------------------------------------------------- #


def _paper(token):
    row = _item(token)
    if row.type != "paper":
        raise FunctionError(
            "not_a_paper", "Only papers have a full text to fetch.", "Pass a paper."
        )
    return row


def _title(row) -> str:
    return str((row.metadata or {}).get("title") or "this paper")[:160]


def _settled(caller, row):
    """Everything about this request that needs no yes: who may ask, and a
    paper that is stored, being fetched, or cannot be looked up. Returns a
    :class:`Result` when nothing needs doing; raises when it cannot be done."""
    from . import asking

    user = getattr(caller, "user", None)
    try:
        asking.check_person(user)
    except asking.NotAllowed as no:
        raise FunctionError(no.code, no.detail, no.fix) from None
    doc = asking.stored(row)
    if doc is not None:
        info = _doc_info(doc)
        return Result(
            content=f"Already stored ({doc.source}). Read it with "
            f"fulltext_read_paper(document='{{ref:{info.ref}}}').",
            refs=[info],
        )
    running = asking.running_for(user, row)
    if running is not None:
        return Result(
            content="This paper is already being fetched for the person. Check "
            "with fulltext_request_status(item=...) in a moment."
        )
    if not asking.ids_of(row):
        raise FunctionError(
            "invalid_identifier",
            "The paper has no DOI, PMID, PMCID or arXiv id, so it can't be looked up.",
            "Answer from the abstract and say so.",
        )
    try:
        asking.check_limit(user)
    except asking.NotAllowed as no:
        raise FunctionError(no.code, no.detail, no.fix) from None
    return None


def prepare_request_paper(caller, item):
    """What the person is asked: "Get the full text of “Title”?"."""
    from . import limits

    row = _paper(item)
    done = _settled(caller, row)
    if done is not None:
        return done
    allowance = limits.for_person(caller.user)
    if allowance.cap is None:
        detail = (
            "Mycelium looks for a legal copy: open access first, then the "
            "publishers this instance holds keys for."
        )
    else:
        detail = (
            f"Uses 1 of your {allowance.cap} paper requests today "
            f"({allowance.left} left)."
        )
    return Proposal(summary=f"Get the full text of “{_title(row)}”", detail=detail)


def fulltext_request_paper(caller, item):
    """Start the request (the checks again: time passed since the card), then
    wait a little for it, so Mylo can usually read the paper in this turn."""
    from . import asking, read

    row = _paper(item)
    done = _settled(caller, row)
    if done is not None:
        return done
    req = asking.start(caller.user, row, via="mylo")
    deadline = time.monotonic() + WAIT_SECONDS
    state = read.request_state(req.pk)
    while state is not None and not state.finished and time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
        state = read.request_state(req.pk)
    if state is None or not state.finished:
        return Result(
            content="Asked for the full text; it is still being fetched. Answer "
            "from the abstract for now and say the full text is on its way; it "
            "will appear on the paper in the app, and fulltext_request_status "
            "says where it stands."
        )
    if state.document_id:
        doc = read.document_by_id(uuid.UUID(state.document_id))
        if doc is not None:
            info = _doc_info(doc)
            return Result(
                content=f"Fetched and stored ({doc.source}). Read it now with "
                f"fulltext_read_paper(document='{{ref:{info.ref}}}').",
                refs=[info],
            )
    return Result(
        content="Could not get the full text: "
        + (state.explanation or "no legal copy was found.")
        + (" Trying again later may work." if state.retryable else "")
        + " Answer from the abstract and say so."
    )


def fulltext_request_status(caller, item=None):
    from .models import FulltextRequest

    user = getattr(caller, "user", None)
    if user is None:
        raise FunctionError("no_account", "Only people with an account ask for papers.")
    rows = FulltextRequest.objects.filter(requester=user).select_related("content_item")
    if item:
        rows = rows.filter(content_item=_item(item))
    rows = list(rows.order_by("-created_at")[: 1 if item else 10])
    if not rows:
        return Result(
            content="The person has not asked for "
            + ("this paper." if item else "any papers yet.")
        )
    lines = []
    for r in rows:
        title = _title(r.content_item) if r.content_item else str(r.identifier)[:120]
        state = "still running" if not r.finished else r.status.replace("_", " ")
        line = f"- “{title}”: {state}"
        if r.finished and r.explanation and r.status != "full_text":
            line += f" ({r.explanation})"
        lines.append(line)
    return Result(content="\n".join(lines))


def fulltext_sources(caller):
    from . import service

    rows = service.sources()
    on = [r["label"] for r in rows if r.get("available")]
    off = [
        f"{r['label']} ({r.get('reason') or 'off'})"
        for r in rows
        if not r.get("available")
    ]
    out = ["Sources this Mycelium can fetch from: " + (", ".join(on) or "none")]
    if off:
        out.append("Off here: " + "; ".join(off))
    return Result(content="\n".join(out))


def fulltext_stored(caller, query=None):
    """Stored papers someone in this place asked for (never who asked)."""
    from .models import FulltextRequest

    user = getattr(caller, "user", None)
    scope = caller.scope
    if scope.kind == "personal":
        if width_rank(caller.audience.width) > width_rank("person"):
            raise FunctionError(
                "audience",
                "Your own papers can't be listed to everyone here.",
                "Ask me in a DM.",
            )
        people = [user.pk] if user is not None else []
    else:
        lab = scope.lab
        if lab is None:
            raise FunctionError(
                "no_lab",
                "Stored papers are listed per person or per lab.",
                "Ask in a lab thread or a personal one.",
            )
        from apps.accounts.models import LabMembership

        people = list(
            LabMembership.objects.filter(lab=lab).values_list("user_id", flat=True)
        )
    rows = (
        FulltextRequest.objects.filter(
            requester_id__in=people,
            status=FulltextRequest.Status.FULL_TEXT,
            document__isnull=False,
        )
        .select_related("document")
        .order_by("-finished_at")
    )
    if query:
        rows = rows.filter(document__title__icontains=str(query))
    seen, refs, lines = set(), [], []
    from . import read

    for r in rows[:200]:
        if r.document_id in seen:
            continue
        seen.add(r.document_id)
        doc = read.document_by_id(r.document_id)
        if doc is None:
            continue
        info = _doc_info(doc)
        refs.append(info)
        lines.append(
            f"- {{ref:{info.ref}}} {doc.title or 'untitled'}"
            + (" (subscription copy)" if doc.licensed else "")
        )
        if len(lines) >= 20:
            break
    if not lines:
        return Result(content="No papers are stored here yet.")
    return Result(content="\n".join(lines), refs=refs)
