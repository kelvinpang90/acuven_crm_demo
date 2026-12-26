from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, require_role
from app.models.user import User
from app.schemas.project import (
    ProjectAdvance,
    ProjectCreate,
    ProjectFromDealCreate,
    ProjectUpdate,
)
from app.services import project_service
from app.services.project_service import ProjectFromDealError
from app.utils.response import fail, ok

router = APIRouter()

_FROM_DEAL_ERRORS = {
    "NOT_FOUND": (404, "Deal not found"),
    "DEAL_NOT_WON": (400, "Deal is not won"),
    "PROJECT_EXISTS": (409, "This deal already has a project"),
}


def _from_deal_failure(err: ProjectFromDealError):
    status_code, message = _FROM_DEAL_ERRORS[err.code]
    return fail(message, code=err.code, fields=err.fields or None, status_code=status_code)


@router.get("")
async def list_projects(
    db: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[User, Depends(get_current_user)],
):
    projects = await project_service.list_projects(db)
    return ok(data=projects)


@router.post("")
async def create_project(
    body: ProjectCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[User, Depends(get_current_user)],
):
    project = await project_service.create_project(db, body.model_dump())
    await db.commit()
    return ok(data=project, message="Project created", status_code=201)


@router.post("/seed-demo")
async def seed_demo(
    db: Annotated[AsyncSession, Depends(get_db)],
    # Wipes both project tables before reseeding.
    _current_user: Annotated[User, Depends(require_role("admin"))],
):
    count = await project_service.seed_demo(db)
    await db.commit()
    return ok(data={"seeded": count}, message="Demo data reseeded")


# Declared before "/{project_id}/advance" so a deal id of "advance" still lands here.
@router.get("/from-deal/{deal_id}")
async def get_deal_prefill(
    deal_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        prefill = await project_service.get_deal_prefill(db, current_user, deal_id)
    except ProjectFromDealError as err:
        return _from_deal_failure(err)
    return ok(data=prefill)


@router.post("/from-deal/{deal_id}")
async def create_project_from_deal(
    deal_id: str,
    body: ProjectFromDealCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        project = await project_service.create_project_from_deal(
            db, current_user, deal_id, body.model_dump()
        )
    except ProjectFromDealError as err:
        # Raised before anything is written, or after the whole transaction has
        # been rolled back, so the commit in get_db stores nothing.
        return _from_deal_failure(err)
    await db.commit()
    return ok(data=project, message="Project created", status_code=201)


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    project = await project_service.get_project(db, project_id)
    if not project:
        return fail("Project not found", code="NOT_FOUND", status_code=404)
    # Only the detail carries the source, judged by the caller's own access (4.4).
    project["deal"] = await project_service.get_project_deal(db, current_user, project_id)
    return ok(data=project)


@router.put("/{project_id}")
async def update_project(
    project_id: str,
    body: ProjectUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        project = await project_service.update_project(db, project_id, body.model_dump())
    except ValueError as exc:
        return fail(str(exc), code="VALIDATION_ERROR", status_code=400)
    if not project:
        return fail("Project not found", code="NOT_FOUND", status_code=404)
    await db.commit()
    return ok(data=project, message="Updated successfully")


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[User, Depends(get_current_user)],
):
    deleted = await project_service.delete_project(db, project_id)
    if not deleted:
        return fail("Project not found", code="NOT_FOUND", status_code=404)
    await db.commit()
    return ok(message="Deleted successfully")


@router.post("/{project_id}/advance")
async def advance_project(
    project_id: str,
    body: ProjectAdvance,
    db: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        project = await project_service.advance_step(
            db,
            project_id,
            body.note,
            body.satisfaction_score,
            body.customer_feedback,
            body.signature_data,
        )
    except ValueError as exc:
        return fail(str(exc), code="VALIDATION_ERROR", status_code=400)
    if not project:
        return fail("Project not found", code="NOT_FOUND", status_code=404)
    await db.commit()
    return ok(data=project, message="Advanced to next step")
