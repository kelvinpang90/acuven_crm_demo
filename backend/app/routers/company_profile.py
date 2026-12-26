from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, require_role
from app.models.user import User
from app.schemas.company_profile import CompanyProfileUpdate
from app.services import company_profile_service
from app.utils.response import ok

router = APIRouter()


@router.get("")
async def read_company_profile(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return ok(data=await company_profile_service.get_company_profile(db))


@router.put("")
async def replace_company_profile(
    body: CompanyProfileUpdate,
    _current_user: Annotated[User, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await company_profile_service.replace_company_profile(db, body)
    # The test `get_db` does not commit (docs/quotation.md section 2).
    await db.commit()
    return ok(data=await company_profile_service.get_company_profile(db))
