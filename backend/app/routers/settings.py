from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..config import get_settings
from ..models import AccountMetricSnapshot, CollectionSchedule, Role, User, Video, utc_now
from ..schemas import CollectionScheduleOut, CollectionScheduleUpdate, RuntimeStatus
from ..services.collection_schedule import get_collection_schedule, next_collection_run, validate_timezone


router = APIRouter(prefix="/settings", tags=["settings"])
app_settings = get_settings()


def schedule_out(schedule: CollectionSchedule) -> CollectionScheduleOut:
    return CollectionScheduleOut(
        enabled=schedule.enabled,
        timezone=schedule.timezone,
        times=schedule.times,
        next_run_at=next_collection_run(schedule),
        updated_at=schedule.updated_at,
    )


@router.get("/runtime", response_model=RuntimeStatus)
def runtime_status(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> RuntimeStatus:
    has_demo_records = bool(
        db.scalar(
            select(AccountMetricSnapshot.id)
            .where(AccountMetricSnapshot.raw_payload["source"].as_string() == "demo")
            .limit(1)
        )
        or db.scalar(
            select(Video.id).where(Video.raw_payload["source"].as_string() == "demo").limit(1)
        )
    )
    data_mode = "demo" if app_settings.seed_demo_data else ("mixed" if has_demo_records else "real")
    return RuntimeStatus(
        app_env=app_settings.app_env,
        data_mode=data_mode,
        seed_demo_data=app_settings.seed_demo_data,
    )


@router.get("/collection-schedule", response_model=CollectionScheduleOut)
def get_schedule(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> CollectionScheduleOut:
    schedule = get_collection_schedule(db)
    db.commit()
    db.refresh(schedule)
    return schedule_out(schedule)


@router.put("/collection-schedule", response_model=CollectionScheduleOut)
def update_schedule(
    payload: CollectionScheduleUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> CollectionScheduleOut:
    validate_timezone(payload.timezone)
    schedule = get_collection_schedule(db)
    schedule.enabled = payload.enabled
    schedule.timezone = payload.timezone
    schedule.times = payload.times
    schedule.updated_at = utc_now()
    write_audit(
        db,
        user=user,
        action="settings.collection_schedule.update",
        resource_type="collection_schedule",
        resource_id="1",
        detail=payload.model_dump(),
        request=request,
    )
    db.commit()
    db.refresh(schedule)
    return schedule_out(schedule)
