from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_roles
from ..database import get_db
from ..models import InteractionMessage, InteractionType, Platform, PlatformAccount, Role, User, utc_now
from ..schemas import InteractionOut, InteractionSummary


router = APIRouter(prefix="/interactions", tags=["interactions"])


def interaction_out(db: Session, item: InteractionMessage) -> InteractionOut:
    account = db.get(PlatformAccount, item.account_id)
    return InteractionOut.model_validate(item).model_copy(update={
        "account_name": account.display_name if account else None,
        "platform": account.platform if account else None,
    })


@router.get("", response_model=list[InteractionOut])
def list_interactions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    platform: Platform | None = None,
    account_id: str | None = None,
    interaction_type: InteractionType | None = None,
    unread_only: bool = False,
    limit: int = Query(default=200, ge=1, le=500),
) -> list[InteractionOut]:
    statement = select(InteractionMessage).join(PlatformAccount).order_by(InteractionMessage.occurred_at.desc()).limit(limit)
    if platform:
        statement = statement.where(PlatformAccount.platform == platform)
    if account_id:
        statement = statement.where(InteractionMessage.account_id == account_id)
    if interaction_type:
        statement = statement.where(InteractionMessage.interaction_type == interaction_type)
    if unread_only:
        statement = statement.where(InteractionMessage.is_read.is_(False))
    return [interaction_out(db, item) for item in db.scalars(statement)]


@router.get("/summary", response_model=InteractionSummary)
def summary(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> InteractionSummary:
    total = db.scalar(select(func.count()).select_from(InteractionMessage)) or 0
    unread = db.scalar(select(func.count()).select_from(InteractionMessage).where(InteractionMessage.is_read.is_(False))) or 0
    return InteractionSummary(unread=unread, total=total)


@router.post("/{message_id}/read", status_code=204)
def mark_read(
    message_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> None:
    item = db.get(InteractionMessage, message_id)
    if not item:
        raise HTTPException(status_code=404, detail="消息不存在")
    item.is_read = True
    item.read_at = utc_now()
    db.commit()


@router.post("/read-all", status_code=204)
def mark_all_read(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> None:
    db.execute(update(InteractionMessage).where(InteractionMessage.is_read.is_(False)).values(is_read=True, read_at=utc_now()))
    db.commit()
