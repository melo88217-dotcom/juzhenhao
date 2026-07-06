from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..models import ExecutorCommand, Platform, PlatformAccount, Role, User, Video, utc_now
from ..schemas import VideoOut
from ..services.serializers import video_out


router = APIRouter(prefix="/videos", tags=["videos"])


@router.get("", response_model=list[VideoOut])
def list_videos(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    platform: Platform | None = None,
    account_id: str | None = None,
    keyword: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[VideoOut]:
    statement = (
        select(Video)
        .join(PlatformAccount)
        .where(Video.is_published.is_(True))
        .order_by(Video.published_at.desc())
        .limit(limit)
    )
    if platform:
        statement = statement.where(PlatformAccount.platform == platform)
    if account_id:
        statement = statement.where(Video.account_id == account_id)
    if keyword:
        statement = statement.where(Video.title.contains(keyword))
    return [video_out(db, item) for item in db.scalars(statement)]


@router.post("/{video_id}/refresh", status_code=202)
def refresh_video(
    video_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> dict:
    video = db.get(Video, video_id)
    if not video or not video.is_published:
        raise HTTPException(status_code=404, detail="已发布作品不存在")
    account = db.get(PlatformAccount, video.account_id)
    if not account or not account.executor_id:
        raise HTTPException(status_code=409, detail="该作品所属账号尚未绑定执行终端")
    active = next(
        (
            command
            for command in db.scalars(
                select(ExecutorCommand).where(
                    ExecutorCommand.account_id == account.id,
                    ExecutorCommand.kind == "collect_video",
                    ExecutorCommand.status.in_(("queued", "running")),
                )
            )
            if command.payload.get("platform_video_id") == video.platform_video_id
        ),
        None,
    )
    if active:
        return {"command_id": active.id, "status": active.status, "reused": True}
    command = ExecutorCommand(
        executor_id=account.executor_id,
        account_id=account.id,
        kind="collect_video",
        payload={
            "platform": account.platform.value,
            "account_id": account.id,
            "platform_video_id": video.platform_video_id,
            "requested_at": utc_now().isoformat(),
        },
    )
    db.add(command)
    db.flush()
    write_audit(
        db,
        user=user,
        action="video.refresh.request",
        resource_type="executor_command",
        resource_id=command.id,
        detail={"video_id": video.id},
        request=request,
    )
    db.commit()
    return {"command_id": command.id, "status": "queued", "reused": False}
