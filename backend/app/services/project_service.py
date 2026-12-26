"""Business logic for the self-contained project tracking module.

Returns plain dicts shaped to match the frontend `Project` type
(services/projects.ts): field `last_updated_at` maps to the DB `updated_at`.
No project dict carries `deal_id`: whoever cannot see the deal must not learn
that the project has one (docs/won-deal-to-project.md 4.4).
"""

import re
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.project_seed import build_seed_rows, photos_for
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.project import Project, ProjectStepHistory
from app.models.user import User
from app.services.access_service import may_access_contact, may_access_deal

MIN_STEP = 1
MAX_STEP = 12

# A won deal has been through enquiry to quotation: its project starts at
# "customer confirmation" unless another step is picked (Q2).
FROM_DEAL_DEFAULT_STEP = 5
_ADDRESS_LIMIT = 300
_SERVICE_TYPE_LIMIT = 100
_WHITESPACE = re.compile(r"\s+")


class ProjectFromDealError(Exception):
    """A rule of docs/won-deal-to-project.md 4.1 or 4.2 failed; raised before
    anything is written. `code` is NOT_FOUND, PROJECT_EXISTS or DEAL_NOT_WON;
    PROJECT_EXISTS carries `fields={"project_id": ...}`."""

    def __init__(self, code: str, fields: Optional[dict] = None) -> None:
        super().__init__(code)
        self.code = code
        self.fields = fields or {}


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


async def list_projects(db: AsyncSession) -> list[dict]:
    result = await db.execute(
        select(Project).where(Project.deleted_at.is_(None)).order_by(Project.created_at.desc())
    )
    projects = result.scalars().all()
    if not projects:
        return []

    ids = [p.id for p in projects]
    hist_result = await db.execute(
        select(ProjectStepHistory)
        .where(ProjectStepHistory.project_id.in_(ids))
        .order_by(ProjectStepHistory.step_no.asc())
    )
    history_by_project: dict[str, list[ProjectStepHistory]] = {}
    for h in hist_result.scalars().all():
        history_by_project.setdefault(h.project_id, []).append(h)

    return [_project_to_dict(p, history_by_project.get(p.id, [])) for p in projects]


async def get_project(db: AsyncSession, project_id: str) -> Optional[dict]:
    project = await _get(db, project_id)
    if not project:
        return None
    history = await _load_history(db, project_id)
    return _project_to_dict(project, history)


async def get_project_deal(db: AsyncSession, user: User, project_id: str) -> Optional[dict]:
    """The deal a project was built from, as `user` may see it (4.4).

    None alike when the project has no deal, the deal or its customer is
    deleted, or `user` cannot see the deal, so the answer tells nothing about
    whether there is one. No amount. `contact_id` only when `user` may also
    open the customer, whose owner can differ from the deal's.
    """
    project = await _get(db, project_id)
    if not project or not project.deal_id:
        return None
    found = await _visible_deal(db, user, project.deal_id)
    if not found:
        return None
    deal, contact = found
    may_open_contact = await may_access_contact(db, user, contact.id)
    return {
        "title": deal.title,
        "status": deal.status,
        "contact_id": contact.id if may_open_contact else None,
        "contact_name": contact.name,
    }


async def project_ids_by_deal(db: AsyncSession, deal_ids: list[str]) -> dict[str, str]:
    """deal id -> id of its project that is not deleted, in one query; deals
    without one are left out."""
    if not deal_ids:
        return {}
    result = await db.execute(
        select(Project.deal_id, Project.id).where(
            Project.deal_id.in_(deal_ids), Project.deleted_at.is_(None)
        )
    )
    return {deal_id: project_id for deal_id, project_id in result.all()}


async def get_deal_prefill(db: AsyncSession, user: User, deal_id: str) -> dict:
    """What the new-project form is filled with for a deal (4.1).

    With a project that is not deleted its id is returned whatever the deal's
    status; without one the deal must be won.
    """
    found = await _visible_deal(db, user, deal_id)
    if not found:
        raise ProjectFromDealError("NOT_FOUND")
    deal, contact = found

    project_id = await _live_project_id(db, deal_id)
    if project_id is None and deal.status != "won":
        raise ProjectFromDealError("DEAL_NOT_WON")

    # After a reassignment the deal's owner may no longer open the customer and
    # so does not get the address; the name is on the deal all along.
    address = ""
    if await may_access_contact(db, user, contact.id):
        address = _one_line(contact.address, _ADDRESS_LIMIT)
    return {
        "project_id": project_id,
        "deal_title": deal.title,
        "contact_name": contact.name,
        "customer_name": contact.name,
        "address": address,
        "service_type": _one_line(deal.title, _SERVICE_TYPE_LIMIT),
    }


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------


async def create_project(db: AsyncSession, data: dict) -> dict:
    now = datetime.utcnow()
    current_step = data.get("current_step", 1)
    project = Project(
        id=str(uuid.uuid4()),
        customer_name=data["customer_name"],
        address=data.get("address", ""),
        service_type=data.get("service_type", ""),
        project_manager=data.get("project_manager", ""),
        current_step=current_step,
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    # Backfill history for steps 1..current_step so the timeline reads sensibly.
    for step in range(MIN_STEP, current_step + 1):
        db.add(_history_entry(project.id, step, project.project_manager, now))
    await db.flush()
    history = await _load_history(db, project.id)
    return _project_to_dict(project, history)


async def create_project_from_deal(db: AsyncSession, user: User, deal_id: str, data: dict) -> dict:
    """Create the project of a won deal (4.2). Every check comes before the
    write: the session is committed even when the router answers with an
    error. The deal is not changed and no activity is logged."""
    found = await _visible_deal(db, user, deal_id)
    if not found:
        raise ProjectFromDealError("NOT_FOUND")
    deal, _contact = found

    existing = await _live_project_id(db, deal_id)
    if existing is not None:
        raise ProjectFromDealError("PROJECT_EXISTS", {"project_id": existing})
    if deal.status != "won":
        raise ProjectFromDealError("DEAL_NOT_WON")

    now = datetime.utcnow()
    current_step = data.get("current_step", FROM_DEAL_DEFAULT_STEP)
    project = Project(
        id=str(uuid.uuid4()),
        customer_name=data["customer_name"],
        address=data.get("address", ""),
        service_type=data.get("service_type", ""),
        project_manager=data.get("project_manager", ""),
        current_step=current_step,
        deal_id=deal_id,
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    # Only the picked step, without sample photos: earlier steps did not happen
    # today, and the AI report drafts read this history (Q2).
    entry = _history_entry(project.id, current_step, project.project_manager, now)
    entry.photos = []
    db.add(entry)
    try:
        await db.flush()
    except IntegrityError:
        # Someone else built it after our check. Roll the whole transaction
        # back -- a savepoint would keep reading the old snapshot under MySQL's
        # default isolation and miss their row -- then look again. Only the
        # plain `deal_id` string is used from here on, no loaded object.
        await db.rollback()
        existing = await _live_project_id(db, deal_id)
        if existing is None:
            raise
        raise ProjectFromDealError("PROJECT_EXISTS", {"project_id": existing})
    history = await _load_history(db, project.id)
    return _project_to_dict(project, history)


async def update_project(db: AsyncSession, project_id: str, data: dict) -> Optional[dict]:
    project = await _get(db, project_id)
    if not project:
        return None

    old_step = project.current_step
    requested_step = data.get("current_step")
    if requested_step is not None and requested_step == MAX_STEP and old_step != MAX_STEP:
        # Editing must not be a side door into warranty_active: only advance_step
        # (which collects the satisfaction score + signature) may do that.
        raise ValueError("Cannot set current_step to 12 via edit; use advance instead")

    for key in ("customer_name", "address", "service_type", "project_manager", "current_step"):
        if data.get(key) is not None:
            setattr(project, key, data[key])
    now = datetime.utcnow()
    project.updated_at = now

    # If the step was bumped forward via edit, log the newly-passed steps.
    new_step = project.current_step
    if new_step > old_step:
        for step in range(old_step + 1, new_step + 1):
            db.add(_history_entry(project.id, step, project.project_manager, now))

    await db.flush()
    history = await _load_history(db, project.id)
    return _project_to_dict(project, history)


async def delete_project(db: AsyncSession, project_id: str) -> bool:
    project = await _get(db, project_id)
    if not project:
        return False
    project.deleted_at = datetime.utcnow()
    # Frees the deal's unique index so it can get a new project (4.5); deleted
    # projects cannot be restored, so nothing needs the link afterwards.
    project.deal_id = None
    await db.flush()
    return True


async def advance_step(
    db: AsyncSession,
    project_id: str,
    note: Optional[str] = None,
    satisfaction_score: Optional[int] = None,
    customer_feedback: Optional[str] = None,
    signature_data: Optional[str] = None,
) -> Optional[dict]:
    project = await _get(db, project_id)
    if not project:
        return None
    if project.current_step >= MAX_STEP:
        history = await _load_history(db, project_id)
        return _project_to_dict(project, history)

    now = datetime.utcnow()
    next_step = project.current_step + 1

    if next_step == MAX_STEP:
        # Gate: entering warranty_active requires the customer satisfaction
        # score + signature; feedback text stays optional.
        if satisfaction_score is None or not signature_data:
            raise ValueError(
                "satisfaction_score and signature_data are required to advance into warranty_active"
            )
        project.satisfaction_score = satisfaction_score
        project.customer_feedback = customer_feedback
        project.signature_data = signature_data
        project.signed_at = now

    db.add(_history_entry(project.id, next_step, project.project_manager, now, note))
    project.current_step = next_step
    project.updated_at = now
    await db.flush()
    history = await _load_history(db, project.id)
    return _project_to_dict(project, history)


# ---------------------------------------------------------------------------
# Demo seeding
# ---------------------------------------------------------------------------


async def seed_demo(db: AsyncSession) -> int:
    """Reset both tables and reseed the demo projects relative to now.

    Used by POST /api/projects/seed-demo to refresh the demo before a showing.
    Initial seeding happens in the 007 migration, not here.
    """
    await db.execute(delete(ProjectStepHistory))
    await db.execute(delete(Project))

    project_rows, history_rows = build_seed_rows(datetime.utcnow())
    for row in project_rows:
        db.add(Project(**row))
    for row in history_rows:
        db.add(ProjectStepHistory(**row))
    await db.flush()
    return len(project_rows)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _get(db: AsyncSession, project_id: str) -> Optional[Project]:
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def _visible_deal(
    db: AsyncSession, user: User, deal_id: str
) -> Optional[tuple[Deal, Contact]]:
    """The deal and its customer when `user` may see the deal and neither is
    deleted, else None. `may_access_deal` passes an admin without looking the
    deal up, so existence is checked here for everyone."""
    if not await may_access_deal(db, user, deal_id):
        return None
    deal = (
        await db.execute(select(Deal).where(Deal.id == deal_id, Deal.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if not deal:
        return None
    contact = (
        await db.execute(
            select(Contact).where(Contact.id == deal.contact_id, Contact.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if not contact:
        return None
    return deal, contact


async def _live_project_id(db: AsyncSession, deal_id: str) -> Optional[str]:
    result = await db.execute(
        select(Project.id).where(Project.deal_id == deal_id, Project.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


def _one_line(text: Optional[str], limit: int) -> str:
    """Newlines and runs of whitespace become one space, the ends are trimmed,
    then the first `limit` characters are kept without a trailing space."""
    return _WHITESPACE.sub(" ", text or "").strip()[:limit].rstrip()


async def _load_history(db: AsyncSession, project_id: str) -> list[ProjectStepHistory]:
    result = await db.execute(
        select(ProjectStepHistory)
        .where(ProjectStepHistory.project_id == project_id)
        .order_by(ProjectStepHistory.step_no.asc())
    )
    return list(result.scalars().all())


def _history_entry(
    project_id: str, step_no: int, updated_by: str, entered_at: datetime, note: Optional[str] = None
) -> ProjectStepHistory:
    return ProjectStepHistory(
        id=str(uuid.uuid4()),
        project_id=project_id,
        step_no=step_no,
        entered_at=entered_at,
        updated_by=updated_by,
        note=note,
        photos=photos_for(step_no),
    )


def _project_to_dict(project: Project, history: list[ProjectStepHistory]) -> dict:
    return {
        "id": project.id,
        "customer_name": project.customer_name,
        "address": project.address,
        "service_type": project.service_type,
        "project_manager": project.project_manager,
        "current_step": project.current_step,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "last_updated_at": project.updated_at.isoformat() if project.updated_at else None,
        "satisfaction_score": project.satisfaction_score,
        "customer_feedback": project.customer_feedback,
        "signature_data": project.signature_data,
        "signed_at": project.signed_at.isoformat() if project.signed_at else None,
        "history": [
            {
                "id": h.id,
                "project_id": h.project_id,
                "step_no": h.step_no,
                "entered_at": h.entered_at.isoformat() if h.entered_at else None,
                "updated_by": h.updated_by,
                "note": h.note,
                "photos": h.photos or [],
            }
            for h in history
        ],
    }
