"""Who may have which full text.

* An **open** copy (``licensed=False``) goes to any signed-in, verified account.
* A copy fetched under the instance's publisher keys (``licensed=True``) goes
  only to an account placed at an institution listed in
  ``[tools.fulltext] licensed_institutions``: by the address it verified (never
  a typed affiliation), or by an operator's audited grant. An empty list means
  nobody. This covers the original file, the markdown, and Mylo reading it.
* The public demo's viewer gets no full text through the API at all, and Mylo
  reads it only open copies.

Entries in ``licensed_institutions`` are institution names as the affiliation
directory spells them (``Florida State University``) or email domains
(``fsu.edu``); case does not matter.
"""

from __future__ import annotations

from django.conf import settings

#: Refusal codes, shared by the views and the agent functions.
NOT_ENTITLED = "not_entitled"
LICENSED = "licensed_copy"
DEMO = "demo_read_only"


def is_demo(user) -> bool:
    from apps.demo.world import is_demo_user

    return is_demo_user(user)


def _entries() -> list[str]:
    raw = getattr(settings, "FULLTEXT_LICENSED_INSTITUTIONS", None) or []
    if isinstance(raw, str):
        raw = raw.split(",")
    return [str(e).strip().lower() for e in raw if str(e).strip()]


def _is_domain(entry: str) -> bool:
    return "." in entry and " " not in entry


def placed_at_licensed_institution(user) -> bool:
    """Whether ``user`` is verified (or granted) at a subscribing institution."""
    entries = _entries()
    if not entries or user is None or not getattr(user, "is_authenticated", False):
        return False
    from apps.accounts import institution

    names: set[str] = set()
    domain = ""
    found = institution.verified(user)
    if found is not None:
        names.add(found.name.lower())
        domain = found.domain
    granted = institution.granted(user)
    if granted:
        names.add(granted.lower())
    for entry in entries:
        if _is_domain(entry):
            if domain and (domain == entry or domain.endswith("." + entry)):
                return True
        elif entry in names:
            return True
    return False


def may_read(user, doc) -> bool:
    """Whether the licence lets ``user`` have ``doc``'s text or file (a row or
    a ``read.Document``). The demo refusal is the caller's, separately: the API
    refuses the demo viewer everything, Mylo only licensed copies."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return not doc.licensed or placed_at_licensed_institution(user)


def entitled(user) -> bool:
    """The billing gate (always true while billing is off or not enforced)."""
    from apps.billing.entitlements import Feature, has_feature

    return has_feature(user, Feature.FULLTEXT)
