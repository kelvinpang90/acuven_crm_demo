"""The quotation endpoints (docs/quotation.md 4.3, 4.4 and section 11).

The rules live in `quotation_service`; every refusal it raises comes before
anything is written, so a failure answers without committing. Routes that write
commit themselves: the test `get_db` does not (docs/quotation.md section 2).
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from app.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.quotation import QuotationCreate, QuotationIssue, QuotationUpdate
from app.services import quotation_service
from app.services.quotation_pdf import build_quotation_pdf
from app.services.quotation_service import QuotationError
from app.utils.response import fail, ok

router = APIRouter()

_ERRORS = {
    # Also the answer for a quotation or deal that is not yours, so an id's
    # existence is never confirmed to someone who may not see it.
    "NOT_FOUND": (404, "Quotation not found"),
    "QUOTATION_CHANGED": (409, "This quotation was changed or issued"),
    "COMPANY_PROFILE_MISSING": (400, "The company profile has no name"),
}


def _failure(err: QuotationError):
    status_code, message = _ERRORS[err.code]
    return fail(message, code=err.code, status_code=status_code)


@router.get("")
async def list_quotations(
    deal_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.list_quotations(db, current_user, deal_id)
    except QuotationError as err:
        return _failure(err)
    return ok(data=data)


# Declared before "/{quotation_id}" so "prefill" is not read as an id (4.3).
@router.get("/prefill")
async def get_prefill(
    deal_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.get_prefill(db, current_user, deal_id)
    except QuotationError as err:
        return _failure(err)
    return ok(data=data)


@router.post("")
async def create_quotation(
    body: QuotationCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.create_quotation(db, current_user, body)
    except QuotationError as err:
        return _failure(err)
    await db.commit()
    return ok(data=data, message="Quotation created", status_code=201)


@router.get("/{quotation_id}")
async def get_quotation(
    quotation_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.get_quotation(db, current_user, quotation_id)
    except QuotationError as err:
        return _failure(err)
    return ok(data=data)


@router.put("/{quotation_id}")
async def update_quotation(
    quotation_id: int,
    body: QuotationUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.update_quotation(db, current_user, quotation_id, body)
    except QuotationError as err:
        return _failure(err)
    await db.commit()
    return ok(data=data, message="Updated successfully")


@router.delete("/{quotation_id}")
async def delete_quotation(
    quotation_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        await quotation_service.delete_quotation(db, current_user, quotation_id)
    except QuotationError as err:
        return _failure(err)
    await db.commit()
    return ok(message="Deleted successfully")


@router.post("/{quotation_id}/issue")
async def issue_quotation(
    quotation_id: int,
    body: QuotationIssue,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.issue_quotation(db, current_user, quotation_id, body)
    except QuotationError as err:
        return _failure(err)
    await db.commit()
    return ok(data=data, message="Quotation issued")


@router.post("/{quotation_id}/copy")
async def copy_quotation(
    quotation_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        data = await quotation_service.copy_quotation(db, current_user, quotation_id)
    except QuotationError as err:
        return _failure(err)
    await db.commit()
    return ok(data=data, message="Quotation copied", status_code=201)


@router.get("/{quotation_id}/pdf")
async def download_quotation_pdf(
    quotation_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        content = await quotation_service.get_pdf_content(db, current_user, quotation_id)
    except QuotationError as err:
        return _failure(err)
    # Drawing takes a while; a thread keeps the event loop free (section 5).
    pdf = await asyncio.to_thread(build_quotation_pdf, content)
    # The number is CQ- and digits, so the name needs no quoting (section 11 item 13).
    filename = f"{content['number'] or 'quotation-draft'}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
