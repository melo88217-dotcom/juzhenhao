from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import CollectionSchedule


def get_collection_schedule(db: Session) -> CollectionSchedule:
    schedule = db.get(CollectionSchedule, 1)
    if not schedule:
        schedule = CollectionSchedule(id=1)
        db.add(schedule)
        db.flush()
    return schedule


def validate_timezone(name: str) -> None:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(status_code=422, detail="无效时区") from exc


def next_collection_run(schedule: CollectionSchedule, *, now: datetime | None = None) -> datetime | None:
    if not schedule.enabled or not schedule.times:
        return None
    zone = ZoneInfo(schedule.timezone)
    current = now.astimezone(zone) if now and now.tzinfo else (now.replace(tzinfo=zone) if now else datetime.now(zone))
    for day_offset in (0, 1):
        target_date = (current + timedelta(days=day_offset)).date()
        for value in sorted(schedule.times):
            hour, minute = (int(item) for item in value.split(":"))
            candidate = datetime.combine(target_date, datetime.min.time(), tzinfo=zone).replace(hour=hour, minute=minute)
            if candidate > current:
                return candidate
    return None
