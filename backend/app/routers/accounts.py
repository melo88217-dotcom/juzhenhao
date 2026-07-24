from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..models import (
    AccountArchive,
    AccountMetricSnapshot,
    ExecutorCommand,
    ExecutorNode,
    HealthStatus,
    Platform,
    PlatformAccount,
    PublishJob,
    PublishTask,
    Role,
    User,
    Video,
    utc_now,
    ACTIVE_PLATFORMS,
)
from ..schemas import AccountCreate, AccountDetail, AccountExecutorBind, AccountOut, AccountUpdate, MetricPoint
from ..services.executor_status import is_executor_online
from ..services.serializers import account_out


router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountOut])
def list_accounts(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    platform: Platform | None = None,
    keyword: str | None = Query(default=None, max_length=80),
    archived: bool = False,
) -> list[AccountOut]:
    statement = select(PlatformAccount).order_by(PlatformAccount.created_at.desc())
    archived_ids = select(AccountArchive.account_id)
    statement = statement.where(
        PlatformAccount.id.in_(archived_ids) if archived else ~PlatformAccount.id.in_(archived_ids)
    )
    if platform is None:
        statement = statement.where(PlatformAccount.platform.in_(ACTIVE_PLATFORMS))
    if platform:
        statement = statement.where(PlatformAccount.platform == platform)
    if keyword:
        statement = statement.where(PlatformAccount.display_name.contains(keyword))
    return [account_out(db, item) for item in db.scalars(statement)]


@router.post("", response_model=AccountOut, status_code=201)
def create_account(
    payload: AccountCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> AccountOut:
    account = PlatformAccount(**payload.model_dump())
    db.add(account)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该平台账号已经存在") from exc
    write_audit(db, user=user, action="account.create", resource_type="account", resource_id=account.id, request=request)
    db.commit()
    db.refresh(account)
    return account_out(db, account)


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: str,
    payload: AccountUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> AccountOut:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(account, field, value)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该平台账号已经存在") from exc
    write_audit(
        db,
        user=user,
        action="account.update",
        resource_type="account",
        resource_id=account.id,
        detail={"fields": sorted(changes)},
        request=request,
    )
    db.commit()
    db.refresh(account)
    return account_out(db, account)


@router.post("/{account_id}/archive", status_code=204)
def archive_account(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> None:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    if not db.get(AccountArchive, account.id):
        db.add(AccountArchive(account_id=account.id, archived_by=user.id))
        write_audit(
            db,
            user=user,
            action="account.archive",
            resource_type="account",
            resource_id=account.id,
            detail={"display_name": account.display_name},
            request=request,
        )
        db.commit()


@router.post("/{account_id}/restore", status_code=204)
def restore_account(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> None:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    archive = db.get(AccountArchive, account.id)
    if archive:
        db.delete(archive)
        write_audit(
            db,
            user=user,
            action="account.restore",
            resource_type="account",
            resource_id=account.id,
            detail={"display_name": account.display_name},
            request=request,
        )
        db.commit()


@router.delete("/{account_id}", status_code=204)
def delete_account(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> None:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    jobs = list(db.execute(select(PublishJob.id, PublishJob.task_id).where(PublishJob.account_id == account.id)))
    job_ids = [row.id for row in jobs]
    task_ids = {row.task_id for row in jobs}
    command_filter = ExecutorCommand.account_id == account.id
    if job_ids:
        command_filter = or_(command_filter, ExecutorCommand.publish_job_id.in_(job_ids))
    db.execute(delete(ExecutorCommand).where(command_filter))
    db.execute(delete(PublishJob).where(PublishJob.account_id == account.id))
    archive = db.get(AccountArchive, account.id)
    if archive:
        db.delete(archive)
    db.flush()
    for task_id in task_ids:
        has_remaining_jobs = db.scalar(select(PublishJob.id).where(PublishJob.task_id == task_id).limit(1))
        if not has_remaining_jobs:
            task = db.get(PublishTask, task_id)
            if task:
                db.delete(task)
    resource_id = account.id
    resource_name = account.display_name
    db.delete(account)
    db.flush()
    write_audit(
        db,
        user=user,
        action="account.delete",
        resource_type="account",
        resource_id=resource_id,
        detail={"display_name": resource_name},
        request=request,
    )
    db.commit()


@router.get("/{account_id}", response_model=AccountDetail)
def get_account(
    account_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> AccountDetail:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    snapshots = list(
        db.scalars(
            select(AccountMetricSnapshot)
            .where(AccountMetricSnapshot.account_id == account.id)
            .order_by(AccountMetricSnapshot.snapshot_date.asc())
        )
    )
    base = account_out(db, account).model_dump()
    base["snapshots"] = [
        MetricPoint(
            date=item.snapshot_date,
            followers=item.followers,
            plays=item.plays,
            likes=item.likes,
            comments=item.comments,
            published_count=item.published_count,
            scopes=(item.raw_payload or {}).get("metric_scopes", {}),
        )
        for item in snapshots
    ]
    return AccountDetail(**base)


@router.post("/{account_id}/executor", response_model=AccountOut)
def bind_executor(
    account_id: str,
    payload: AccountExecutorBind,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> AccountOut:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    if payload.executor_id and not db.get(ExecutorNode, payload.executor_id):
        raise HTTPException(status_code=404, detail="执行终端不存在")
    account.executor_id = payload.executor_id
    for command in db.scalars(
        select(ExecutorCommand).where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.status == "queued",
        )
    ):
        command.executor_id = payload.executor_id
    write_audit(
        db,
        user=user,
        action="account.executor.bind",
        resource_type="account",
        resource_id=account.id,
        detail={"executor_id": payload.executor_id},
        request=request,
    )
    db.commit()
    db.refresh(account)
    return account_out(db, account)


@router.post("/{account_id}/sync", status_code=202)
def request_sync(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
    full_published: bool = Query(default=False),
) -> dict:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    if db.get(AccountArchive, account.id):
        raise HTTPException(status_code=409, detail="已归档账号不能发起同步，请先恢复账号")
    if not account.executor_id:
        raise HTTPException(status_code=409, detail="该账号尚未绑定执行终端")
    active_command = db.scalar(
        select(ExecutorCommand)
        .where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.kind == "collect_account",
            ExecutorCommand.status.in_(("queued", "running")),
        )
        .order_by(ExecutorCommand.created_at.desc())
    )
    if active_command:
        if full_published and active_command.payload.get("sync_mode") != "full_published":
            raise HTTPException(status_code=409, detail="当前补采任务结束后，请重新发起全量核对")
        return {"command_id": active_command.id, "status": active_command.status, "reused": True}
    latest_video_id = None if full_published else db.scalar(
        select(Video.platform_video_id)
        .where(
            Video.account_id == account.id,
            Video.is_published.is_(True),
            Video.last_synced_at.is_not(None),
        )
        .order_by(Video.published_at.desc())
        .limit(1)
    )
    command = ExecutorCommand(
        executor_id=account.executor_id,
        account_id=account.id,
        kind="collect_account",
        payload={
            "platform": account.platform.value,
            "account_id": account.id,
            "recent_video_limit": 30,
            "latest_known_video_id": latest_video_id,
            "sync_mode": "full_published" if full_published else "recent_published",
            "requested_at": utc_now().isoformat(),
        },
    )
    db.add(command)
    db.flush()
    write_audit(
        db,
        user=user,
        action="account.sync.full_published.request" if full_published else "account.sync.request",
        resource_type="executor_command",
        resource_id=command.id,
        detail={"sync_mode": command.payload["sync_mode"]},
        request=request,
    )
    db.commit()
    return {"command_id": command.id, "status": "queued", "reused": False}


@router.post("/{account_id}/login", status_code=202)
def request_login(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> dict:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    if db.get(AccountArchive, account.id):
        raise HTTPException(status_code=409, detail="已归档账号不能发起登录，请先恢复账号")
    if not account.executor_id:
        raise HTTPException(status_code=409, detail="该账号尚未绑定执行终端")
    executor = db.get(ExecutorNode, account.executor_id)
    if not is_executor_online(executor):
        raise HTTPException(status_code=409, detail="绑定的执行终端当前离线，请先启动终端")
    command = db.scalar(
        select(ExecutorCommand).where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.kind == "open_login",
            ExecutorCommand.status.in_(("queued", "running")),
        )
    )
    if command and command.status == "queued" and command.executor_id != account.executor_id:
        command.executor_id = account.executor_id
        command.claimed_at = None
        db.commit()
        db.refresh(command)
    if not command:
        command = ExecutorCommand(
            executor_id=account.executor_id,
            account_id=account.id,
            kind="open_login",
            payload={
                "platform": account.platform.value,
                "account_id": account.id,
                "requested_at": utc_now().isoformat(),
            },
        )
        db.add(command)
        db.flush()
        write_audit(
            db,
            user=user,
            action="account.login.request",
            resource_type="executor_command",
            resource_id=command.id,
            request=request,
        )
        db.commit()
    return {"command_id": command.id, "status": command.status, "stage": command.status}


@router.post("/{account_id}/confirm-login", response_model=AccountOut)
def confirm_login(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> AccountOut:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")
    commands = list(db.scalars(
        select(ExecutorCommand)
        .where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.kind == "open_login",
            ExecutorCommand.status == "waiting_human",
        )
        .order_by(ExecutorCommand.created_at.desc())
    ))
    if not commands:
        raise HTTPException(status_code=409, detail="没有等待确认的登录任务，请先点击登录并完成平台登录")
    for command in commands:
        command.status = "completed"
        command.completed_at = utc_now()
        command.requires_human_reason = "运营人员已确认平台账号登录成功"
    account.login_valid = True
    account.consecutive_failures = 0
    if account.health_status == HealthStatus.offline:
        account.health_status = HealthStatus.warning
    inspection = db.scalar(
        select(ExecutorCommand).where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.kind == "inspect_login_identity",
            ExecutorCommand.status.in_(("queued", "running")),
        )
    )
    if not inspection and account.executor_id:
        executor = db.get(ExecutorNode, account.executor_id)
        if is_executor_online(executor):
            inspection = ExecutorCommand(
                executor_id=account.executor_id,
                account_id=account.id,
                kind="inspect_login_identity",
                payload={
                    "platform": account.platform.value,
                    "account_id": account.id,
                    "requested_at": utc_now().isoformat(),
                },
            )
            db.add(inspection)
            db.flush()
    write_audit(
        db,
        user=user,
        action="account.login.confirm",
        resource_type="account",
        resource_id=account.id,
        detail={
            "command_ids": [command.id for command in commands],
            "inspection_command_id": inspection.id if inspection else None,
        },
        request=request,
    )
    db.commit()
    db.refresh(account)
    return account_out(db, account)
