from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user, require_role
from app.models.user import User
from app.services import dashboard_service, forecast_service
from app.utils.response import ok

router = APIRouter()

# The shared HTTPBearer answers 403 when no credentials are sent; the forecast
# must answer 401 for that case, so it checks for them first without auto_error.
_optional_bearer = HTTPBearer(auto_error=False)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _require_credentials(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_optional_bearer)],
) -> None:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )


@router.get("/admin")
async def admin_dashboard(
    user: Annotated[User, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    data = await dashboard_service.get_admin_dashboard(db)
    return ok(data=data)


@router.get("/manager")
async def manager_dashboard(
    user: Annotated[User, Depends(require_role("manager"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    data = await dashboard_service.get_manager_dashboard(db, user)
    return ok(data=data)


@router.get("/sales")
async def sales_dashboard(
    user: Annotated[User, Depends(require_role("sales"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    data = await dashboard_service.get_sales_dashboard(db, user)
    return ok(data=data)


@router.get("/leaderboard")
async def leaderboard(
    user: Annotated[User, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str = Query(
        default=None,
        description="YYYY-MM format, defaults to current month",
    ),
):
    if not month:
        now = datetime.utcnow()
        month = f"{now.year}-{now.month:02d}"
    data = await dashboard_service.get_leaderboard(db, month)
    return ok(data=data)


@router.get("/team-leaderboard")
async def team_leaderboard(
    user: Annotated[User, Depends(require_role("manager"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    month: str = Query(
        default=None,
        description="YYYY-MM format, defaults to current month",
    ),
):
    if not month:
        now = datetime.utcnow()
        month = f"{now.year}-{now.month:02d}"
    data = await dashboard_service.get_team_leaderboard(db, user, month)
    return ok(data=data)


@router.get("/gmv-trend")
async def gmv_trend(
    user: Annotated[User, Depends(require_role("admin", "manager"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    period: str = Query(default="month", description="month or year"),
):
    data = await dashboard_service.get_gmv_trend(db, period)
    return ok(data=data)


@router.get("/forecast")
async def forecast(
    # Declared before the user so a request without credentials stops here.
    _credentials: Annotated[None, Depends(_require_credentials)],
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    # docs/sales-forecast.md 4.3: every role, scoped like its dashboard; the
    # time is read once here and every bucket is derived from it.
    data = await forecast_service.build_forecast(db, user=user, now=_now())
    return ok(data=data)
