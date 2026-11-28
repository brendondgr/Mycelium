"""The vocabulary a tool uses to give the Mylo agent functions and references.

Standard library only, like ``spec.py``: a tool contributes to the agent by
declaring ``agent = "tools.<name>.agent"`` in its ``tool.py`` and exporting
``FUNCTIONS`` and ``REFS`` from that module, written in the classes below. It
never imports the agent tool, so the agent can be disabled or deleted and the
contributing tool still loads (and the agent never depends on it either).

The permission fields (``risk``, ``output``, ``scopes``, ``min_role``) have no
defaults on purpose: the agent's declaration test fails a function that leaves
one out. See docs/plans/mylo-agent/permissions.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: What a function may do. ``read`` and ``external`` load; ``external`` (it
#: reaches outside Mycelium, e.g. fetching a paper) runs only after the person
#: who asked says yes (docs/plans/mylo-agent/permissions.md, "Modes and
#: confirmation").
RISKS = ("read", "write", "external", "destructive")
#: Visibility widths, narrowest first. A function may run only when its
#: ``output`` is at least as wide as the audience of the reply. ``public`` is a
#: project scoped to any verified account, and the audience of a Discord server
#: holding more than one lab's or department's people; ``instance`` is the
#: shared corpus, readable by anyone.
WIDTHS = ("person", "project", "lab", "department", "public", "instance")
#: Thread scopes.
SCOPES = ("personal", "lab", "department", "project")
#: Roles per scope kind, lowest first.
ROLES = {
    "lab": ("viewer", "member", "admin", "owner"),
    "department": ("viewer", "member", "admin", "owner"),
    "project": ("viewer", "editor"),
}
SURFACES = ("web", "discord", "cli", "token")
#: What a Discord guest (someone in a bound server with no Mycelium account)
#: may be told, lowest first. ``off``: nothing. ``public``: the thread's post
#: and the public corpus. ``no_people``: also the lab's or department's own
#: material (projects, feeds), which names the members it names — a project's
#: member list, a slate's "who should look" — but no function that looks
#: people up. ``full``: also those functions (S-16; Q-092).
GUEST_LEVELS = ("off", "public", "no_people", "full")


def guest_rank(level: str | None) -> int:
    return GUEST_LEVELS.index(level) if level in GUEST_LEVELS else 0


def width_rank(width: str) -> int:
    return WIDTHS.index(width)


@dataclass(frozen=True)
class AgentFunction:
    """One function the model can call.

    ``handler`` is ``"package.module:function"`` taking ``(caller, **args)``
    and returning a :class:`Result`. Object arguments carry ``"x-ref": kind``
    in ``parameters`` so the gate clears each one before the handler runs.
    """

    name: str
    summary: str
    description: str
    parameters: dict
    handler: str
    risk: str
    output: str
    scopes: tuple
    min_role: dict
    surfaces: tuple = ("web", "discord", "cli")
    #: A ``features.*`` key (``"features.collab_search"``) and/or an
    #: entitlement feature (``"entitlement:agent_files"``) that must be on.
    feature: str | None = None
    core: bool = False
    examples: tuple = ()
    confirm: tuple = ()
    #: Also write an AuditEvent (reading another person's data).
    audit: bool = False
    #: The group it is listed and switched off under. Defaults to the part of
    #: the name before the first underscore (``corpus_search`` → ``corpus``).
    group: str = ""
    #: What a surface shows while the function runs: a short present-tense
    #: label, optionally with ``{argument}`` slots (``"Reading {item}"``,
    #: ``"Searching the corpus for “{query}”"``). It is the only part of a
    #: call a person sees (``tools/agent/activity.py``); a slot naming an
    #: ``x-ref`` argument shows the object's title, never its id. Use slots
    #: only for required arguments. A framework test fails an empty label.
    activity: str = ""
    #: The lowest guest level at which a Discord guest is offered this
    #: function (``"public"``, ``"no_people"``, ``"full"``), or ``None``:
    #: never. Guests are refused by default; a function opts in only when
    #: its handler takes the lab or department from the place, never from
    #: the asker's own account.
    guest: str | None = None
    #: For a function that needs the person's yes (risk above ``read``):
    #: ``"package.module:function"`` taking ``(caller, **args)``, run before
    #: the person is asked. It returns a :class:`Proposal` (what the approval
    #: card says), or a :class:`Result` when nothing needs doing (the paper is
    #: already stored), or raises :class:`FunctionError` when it cannot be done
    #: at all (no identifiers, the daily limit is spent), so nobody is asked a
    #: question whose "yes" would fail. Without it the card shows the
    #: function's ``activity`` line.
    prepare: str = ""

    def __post_init__(self) -> None:
        if not self.group:
            object.__setattr__(self, "group", self.name.split("_", 1)[0])

    def schema(self) -> dict:
        """The OpenAI ``tools=`` entry, with the private ``x-ref`` marks removed."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": _strip_private(self.parameters),
            },
        }

    def ref_args(self) -> dict[str, str]:
        """``{argument: ref kind}`` for every ``x-ref`` property (top level,
        or the items of an array property)."""
        out: dict[str, str] = {}
        for key, prop in (self.parameters.get("properties") or {}).items():
            kind = prop.get("x-ref") or (prop.get("items") or {}).get("x-ref")
            if kind:
                out[key] = kind
        return out


def activity_problems(fn: AgentFunction) -> list[str]:
    """Why a function's activity label is unusable; empty when it is sound."""
    import string

    label = (fn.activity or "").strip()
    if not label:
        return [f"{fn.name}: no activity label"]
    out = []
    props = (fn.parameters or {}).get("properties") or {}
    required = set((fn.parameters or {}).get("required") or ())
    try:
        slots = [s for _, s, _, _ in string.Formatter().parse(label) if s]
    except ValueError as exc:
        return [f"{fn.name}: activity label does not parse ({exc})"]
    for slot in slots:
        if slot not in props:
            out.append(f"{fn.name}: activity slot {{{slot}}} is not a parameter")
        elif slot not in required:
            out.append(f"{fn.name}: activity slot {{{slot}}} is not required")
    return out


def _strip_private(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: _strip_private(v) for k, v in value.items() if not k.startswith("x-")
        }
    if isinstance(value, list):
        return [_strip_private(v) for v in value]
    return value


@dataclass(frozen=True)
class RefInfo:
    """A resolved, visible object: what the thread numbers ``#n``."""

    kind: str
    key: str
    title: str
    #: One or two lines for the card the model and the person see.
    card: str = ""
    #: The widest audience this object may be shown to.
    output: str = "person"
    #: How the model reads more ("fulltext_read_paper(ref='#3')").
    read_with: str = ""
    #: Text that came from outside (a paper, a grant, a file): wrapped as
    #: untrusted wherever the model reads it.
    untrusted: bool = False

    @property
    def ref(self) -> str:
        return f"{self.kind}:{self.key}"


@dataclass(frozen=True)
class RefKind:
    """A kind of object people can tag with ``@`` and functions can take.

    ``resolve`` is ``"module:function"`` taking ``(caller, key)`` and returning
    a :class:`RefInfo`, or ``None`` when the object does not exist **or** the
    caller may not see it — the two are never told apart. ``search`` (optional)
    takes ``(caller, query, limit)`` and returns ``RefInfo``s for the @ picker.
    """

    kind: str
    resolve: str
    search: str | None = None
    summary: str = ""


@dataclass
class Result:
    """What a handler returns.

    ``content`` is what the model reads. ``refs`` are the objects it surfaced;
    the agent numbers them ``#n`` in the thread. ``untrusted`` marks content
    that came from outside (paper text, file text), which the agent wraps.
    """

    content: str
    data: Any = None
    refs: list[RefInfo] = field(default_factory=list)
    untrusted: bool = False


@dataclass(frozen=True)
class Proposal:
    """What the person is asked to approve. ``summary`` is one plain line
    ("Get the full text of “Title”"); ``detail`` says what it costs or where
    it comes from ("Uses 1 of your 25 paper requests today")."""

    summary: str
    detail: str = ""


class FunctionError(Exception):
    """A handler's refusal or failure, in a shape the model can act on."""

    def __init__(self, code: str, detail: str, fix: str = "") -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.fix = fix

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail, "fix": self.fix}
