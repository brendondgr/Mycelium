"""How many papers a person, and the instance, may fetch on request per day.

The numbers belong to whoever runs the instance:

* ``limits.fulltext_requests_per_person_day`` and
  ``limits.fulltext_requests_per_instance_day`` in ``mycelium.toml``
  (``"unlimited"`` or a number; the deployment profile gives the default);
* a staff override (:class:`~tools.fulltext.models.FulltextLimit`, in Django
  admin) for one person, lab or department. A person's own row wins; otherwise
  the most generous row among the labs and departments they belong to; an
  override wins over the file.

A day is the instance's local calendar day. Every request row a person causes
counts, whatever became of it, because each one may have spent publisher
quota; asking for a paper that is already stored creates no row and costs
nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import FulltextLimit, FulltextRequest

LIMIT = "limit_reached"


@dataclass(frozen=True)
class Allowance:
    cap: int | None  # None = unlimited
    used: int
    resets_at: datetime

    @property
    def left(self) -> int | None:
        return None if self.cap is None else max(0, self.cap - self.used)

    def as_dict(self) -> dict:
        return {
            "per_day": self.cap,
            "used_today": self.used,
            "left_today": self.left,
            "resets_at": self.resets_at.isoformat(),
        }


def _day_start() -> datetime:
    today = timezone.localdate()
    return timezone.make_aware(datetime.combine(today, time.min))


def _instance_limit(name: str) -> int | None:
    from apps.billing.entitlements import instance_limit

    return instance_limit(name)


def person_cap(user) -> int | None:
    """The daily cap that applies to ``user`` (``None`` = unlimited)."""
    rows = FulltextLimit.objects
    own = rows.filter(scope=FulltextLimit.Scope.USER, object_id=str(user.pk)).first()
    if own is not None:
        return own.per_day
    from apps.accounts.models import DeptMembership, LabMembership

    labs = [
        str(i)
        for i in LabMembership.objects.filter(user=user).values_list(
            "lab_id", flat=True
        )
    ]
    depts = [
        str(i)
        for i in DeptMembership.objects.filter(user=user).values_list(
            "department_id", flat=True
        )
    ]
    org = list(
        rows.filter(scope=FulltextLimit.Scope.LAB, object_id__in=labs).values_list(
            "per_day", flat=True
        )
    ) + list(
        rows.filter(
            scope=FulltextLimit.Scope.DEPARTMENT, object_id__in=depts
        ).values_list("per_day", flat=True)
    )
    if org:
        return None if any(v is None for v in org) else max(org)
    return _instance_limit("fulltext_requests_per_person_day")


def for_person(user) -> Allowance:
    start = _day_start()
    used = FulltextRequest.objects.filter(requester=user, created_at__gte=start).count()
    return Allowance(person_cap(user), used, start + timedelta(days=1))


def for_instance() -> Allowance:
    start = _day_start()
    used = FulltextRequest.objects.filter(
        requester__isnull=False, created_at__gte=start
    ).count()
    return Allowance(
        _instance_limit("fulltext_requests_per_instance_day"),
        used,
        start + timedelta(days=1),
    )


def refusal(user, wanted: int) -> dict | None:
    """Why ``user`` may not start ``wanted`` more requests now, or ``None``."""
    if wanted <= 0:
        return None
    mine = for_person(user)
    if mine.left is not None and wanted > mine.left:
        return {
            "code": LIMIT,
            "detail": (
                f"You can ask for {mine.cap} papers a day and have "
                f"{mine.left} left today."
            ),
            "fix": "Try again after the limit resets, or ask your Mycelium "
            "operator to raise it.",
            "allowance": mine.as_dict(),
        }
    everyone = for_instance()
    if everyone.left is not None and wanted > everyone.left:
        return {
            "code": LIMIT,
            "detail": "This Mycelium has fetched as many papers today as its "
            "operator allows.",
            "fix": "Try again after the limit resets.",
            "allowance": everyone.as_dict(),
        }
    return None
