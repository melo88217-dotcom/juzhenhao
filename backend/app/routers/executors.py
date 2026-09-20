import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, hash_password, require_roles, verify_password
from ..database import get_db
from ..models import (
    AccountMetricSnapshot,
    Asset,
    ExecutorCommand,
    ExecutorNode,
    ExecutorPairingCode,
    HealthStatus,
    InteractionConversationCursor,
    InteractionMessage,
    InteractionBaseline,
    InteractionPollingState,
    InteractionSeenItem,
    InteractionType,
    JobStatus,
    PlatformAccount,
    PublishJob,
    PublishTask,
    Role,
    User,
    Video,
    VideoMetricSnapshot,
    utc_now,
)
from ..schemas import (
    CommandOut,
    CommandReport,
    ExecutorCreate,
    ExecutorCreated,
    ExecutorOut,
    ExecutorPairIn,
    HeartbeatIn,
    PairingCodeCreate,
    PairingCodeOut,
)
from ..services.executor_status import is_executor_online
from ..services.matrix_assets import persist_login_observation
from .tasks import get_task_or_404, recompute_task_status


router = APIRouter(prefix="/executors", tags=["executors"])
PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def command_out(db: Session, command: ExecutorCommand) -> CommandOut:
    account = db.get(PlatformAccount, command.account_id) if command.account_id else None
    executor = db.get(ExecutorNode, command.executor_id) if command.executor_id else None
    return CommandOut.model_validate(command).model_copy(
        update={
            "account_name": account.display_name if account else None,
            "executor_name": executor.name if executor else None,
        }
    )


def authenticate_executor(
    db: Annotated[Session, Depends(get_db)],
    x_executor_id: Annotated[str, Header()],
    x_executor_token: Annotated[str, Header()],
) -> ExecutorNode:
    node = db.get(ExecutorNode, x_executor_id)
    if not node or not node.enabled or not verify_password(x_executor_token, node.token_hash):
        raise HTTPException(status_code=401, detail="执行端认证失败")
    return node


@router.get("", response_model=list[ExecutorOut])
def list_executors(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[ExecutorNode]:
    nodes = list(db.scalars(select(ExecutorNode).order_by(ExecutorNode.created_at.desc())))
    for node in nodes:
        node.status = "online" if is_executor_online(node) else "offline"
    return nodes


@router.post("", response_model=ExecutorCreated, status_code=201)
def create_executor(
    payload: ExecutorCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> ExecutorCreated:
    if db.scalar(select(ExecutorNode).where(ExecutorNode.name == payload.name)):
        raise HTTPException(status_code=409, detail="执行端名称已存在")
    raw_token = secrets.token_urlsafe(32)
    node = ExecutorNode(name=payload.name, token_hash=hash_password(raw_token))
    db.add(node)
    db.flush()
    write_audit(db, user=user, action="executor.create", resource_type="executor", resource_id=node.id, request=request)
    db.commit()
    db.refresh(node)
    return ExecutorCreated(**ExecutorOut.model_validate(node).model_dump(), token=raw_token)


@router.post("/pairing-codes", response_model=PairingCodeOut, status_code=201)
def create_pairing_code(
    payload: PairingCodeCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> PairingCodeOut:
    code = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(8))
    pairing = ExecutorPairingCode(
        executor_name=payload.name,
        code_hash=hash_password(code),
        expires_at=utc_now() + timedelta(minutes=10),
        created_by=user.id,
    )
    db.add(pairing)
    db.flush()
    write_audit(
        db,
        user=user,
        action="executor.pairing_code.create",
        resource_type="executor_pairing_code",
        resource_id=pairing.id,
        detail={"executor_name": payload.name},
        request=request,
    )
    db.commit()
    return PairingCodeOut(code=code, expires_at=pairing.expires_at)


@router.post("/pair", response_model=ExecutorCreated)
def pair_executor(payload: ExecutorPairIn, db: Annotated[Session, Depends(get_db)]) -> ExecutorCreated:
    candidates = list(
        db.scalars(
            select(ExecutorPairingCode).where(
                ExecutorPairingCode.used_at.is_(None),
                ExecutorPairingCode.expires_at > utc_now(),
            )
        )
    )
    pairing = next((item for item in candidates if verify_password(payload.code.upper(), item.code_hash)), None)
    if not pairing:
        raise HTTPException(status_code=409, detail="配对码无效、已使用或已过期")
    if db.scalar(select(ExecutorNode).where(ExecutorNode.name == pairing.executor_name)):
        raise HTTPException(status_code=409, detail="该执行终端名称已存在")
    raw_token = secrets.token_urlsafe(32)
    node = ExecutorNode(
        name=pairing.executor_name,
        hostname=payload.hostname,
        token_hash=hash_password(raw_token),
        capabilities=["manual_chrome", "persistent_chrome_profiles"],
    )
    db.add(node)
    pairing.used_at = utc_now()
    db.commit()
    db.refresh(node)
    return ExecutorCreated(**ExecutorOut.model_validate(node).model_dump(), token=raw_token)


@router.post("/{executor_id}/token/reset", response_model=ExecutorCreated)
def reset_executor_token(
    executor_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> ExecutorCreated:
    node = db.get(ExecutorNode, executor_id)
    if not node:
        raise HTTPException(status_code=404, detail="执行终端不存在")
    raw_token = secrets.token_urlsafe(32)
    node.token_hash = hash_password(raw_token)
    write_audit(
        db,
        user=user,
        action="executor.token.reset",
        resource_type="executor",
        resource_id=node.id,
        request=request,
    )
    db.commit()
    db.refresh(node)
    return ExecutorCreated(**ExecutorOut.model_validate(node).model_dump(), token=raw_token)


def set_executor_enabled(
    executor_id: str,
    enabled: bool,
    request: Request,
    db: Session,
    user: User,
) -> ExecutorNode:
    node = db.get(ExecutorNode, executor_id)
    if not node:
        raise HTTPException(status_code=404, detail="执行终端不存在")
    node.enabled = enabled
    if not enabled:
        node.status = "offline"
    write_audit(
        db,
        user=user,
        action=f"executor.{'enable' if enabled else 'disable'}",
        resource_type="executor",
        resource_id=node.id,
        request=request,
    )
    db.commit()
    db.refresh(node)
    return node


@router.post("/{executor_id}/disable", response_model=ExecutorOut)
def disable_executor(
    executor_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> ExecutorNode:
    return set_executor_enabled(executor_id, False, request, db, user)


@router.post("/{executor_id}/enable", response_model=ExecutorOut)
def enable_executor(
    executor_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> ExecutorNode:
    return set_executor_enabled(executor_id, True, request, db, user)


@router.post("/{executor_id}/commands/cancel-pending")
def cancel_pending_executor_commands(
    executor_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> dict[str, int]:
    node = db.get(ExecutorNode, executor_id)
    if not node:
        raise HTTPException(status_code=404, detail="执行终端不存在")
    if node.enabled:
        raise HTTPException(status_code=409, detail="请先停用执行终端，再清理待处理命令")
    commands = list(
        db.scalars(
            select(ExecutorCommand).where(
                ExecutorCommand.executor_id == node.id,
                ExecutorCommand.status.in_(("queued", "running", "waiting_human")),
            )
        )
    )
    for command in commands:
        command.status = "cancelled"
        command.completed_at = utc_now()
    write_audit(
        db,
        user=user,
        action="executor_commands.cancel_pending",
        resource_type="executor",
        resource_id=node.id,
        detail={"cancelled_count": len(commands)},
        request=request,
    )
    db.commit()
    return {"cancelled_count": len(commands)}


@router.delete("/{executor_id}", status_code=204)
def remove_executor(
    executor_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin))],
) -> None:
    node = db.get(ExecutorNode, executor_id)
    if not node:
        raise HTTPException(status_code=404, detail="执行终端不存在")
    if node.enabled:
        raise HTTPException(status_code=409, detail="请先停用执行终端，再执行移除")
    active_command = db.scalar(
        select(ExecutorCommand.id).where(
            ExecutorCommand.executor_id == node.id,
            ExecutorCommand.status.in_(("queued", "running", "waiting_human")),
        ).limit(1)
    )
    if active_command:
        raise HTTPException(status_code=409, detail="该终端仍有待处理命令，请处理完成或取消后再移除")
    accounts = list(db.scalars(select(PlatformAccount).where(PlatformAccount.executor_id == node.id)))
    commands = list(db.scalars(select(ExecutorCommand).where(ExecutorCommand.executor_id == node.id)))
    for account in accounts:
        account.executor_id = None
    for command in commands:
        command.executor_id = None
    node_name = node.name
    db.delete(node)
    db.flush()
    write_audit(
        db,
        user=user,
        action="executor.remove",
        resource_type="executor",
        resource_id=executor_id,
        detail={
            "name": node_name,
            "unbound_accounts": len(accounts),
            "preserved_commands": len(commands),
        },
        request=request,
    )
    db.commit()


@router.post("/heartbeat", response_model=ExecutorOut)
def heartbeat(
    payload: HeartbeatIn,
    db: Annotated[Session, Depends(get_db)],
    node: Annotated[ExecutorNode, Depends(authenticate_executor)],
) -> ExecutorNode:
    node.hostname = payload.hostname
    node.version = payload.version
    node.capabilities = payload.capabilities
    node.status = "online"
    node.last_heartbeat_at = utc_now()
    db.commit()
    db.refresh(node)
    return node


def _asset_file(db: Session, asset_id: str, kind: str) -> FileResponse:
    asset = db.get(Asset, asset_id)
    path_value = asset.video_path if asset and kind == "video" else asset.cover_path if asset else None
    if not path_value:
        raise HTTPException(status_code=404, detail="素材文件不存在")
    path = Path(path_value).resolve()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="素材文件不存在")
    return FileResponse(path, filename=path.name)


@router.get("/assets/{asset_id}/video", response_class=FileResponse)
def download_asset_video(
    asset_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[ExecutorNode, Depends(authenticate_executor)],
) -> FileResponse:
    return _asset_file(db, asset_id, "video")


@router.get("/assets/{asset_id}/cover", response_class=FileResponse)
def download_asset_cover(
    asset_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[ExecutorNode, Depends(authenticate_executor)],
) -> FileResponse:
    return _asset_file(db, asset_id, "cover")


@router.get("/commands", response_model=list[CommandOut])
def list_commands(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[CommandOut]:
    statement = select(ExecutorCommand).order_by(ExecutorCommand.created_at.desc()).limit(limit)
    if status:
        statement = statement.where(ExecutorCommand.status == status)
    return [command_out(db, command) for command in db.scalars(statement)]


@router.post("/commands/claim", response_model=CommandOut | None)
def claim_command(
    db: Annotated[Session, Depends(get_db)],
    node: Annotated[ExecutorNode, Depends(authenticate_executor)],
) -> ExecutorCommand | None:
    stale_before = utc_now() - timedelta(minutes=30)
    stale_commands = list(
        db.scalars(
            select(ExecutorCommand).where(
                ExecutorCommand.executor_id == node.id,
                ExecutorCommand.status == "running",
                ExecutorCommand.claimed_at < stale_before,
            )
        )
    )
    for stale in stale_commands:
        stale.status = "failed"
        stale.error_message = "执行超过 30 分钟未回报，已按超时安全暂停，请人工检查后重试"
        stale.completed_at = utc_now()
    command = db.scalar(
        select(ExecutorCommand)
        .where(ExecutorCommand.status == "queued", ExecutorCommand.executor_id == node.id)
        .order_by(ExecutorCommand.created_at.asc())
        .limit(1)
    )
    if not command:
        return None
    command.status = "running"
    command.executor_id = node.id
    command.claimed_at = utc_now()
    if command.publish_job_id:
        job = db.get(PublishJob, command.publish_job_id)
        if job:
            job.status = JobStatus.running
            job.progress = 10
            job.started_at = utc_now()
    db.commit()
    db.refresh(command)
    return command


@router.get("/commands/{command_id}", response_model=CommandOut)
def get_command(
    command_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> CommandOut:
    command = db.get(ExecutorCommand, command_id)
    if not command:
        raise HTTPException(status_code=404, detail="执行命令不存在")
    return command_out(db, command)


@router.post("/commands/{command_id}/cancel", response_model=CommandOut)
def cancel_command(
    command_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> CommandOut:
    command = db.get(ExecutorCommand, command_id)
    if not command:
        raise HTTPException(status_code=404, detail="执行命令不存在")
    if command.status not in {"queued", "waiting_human"}:
        raise HTTPException(status_code=409, detail="仅排队中或等待人工的命令可以取消")
    command.status = "cancelled"
    command.completed_at = utc_now()
    write_audit(
        db,
        user=user,
        action="executor_command.cancel",
        resource_type="executor_command",
        resource_id=command.id,
        request=request,
    )
    db.commit()
    db.refresh(command)
    return command_out(db, command)


@router.post("/commands/{command_id}/retry", response_model=CommandOut, status_code=201)
def retry_command(
    command_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> CommandOut:
    original = db.get(ExecutorCommand, command_id)
    if not original:
        raise HTTPException(status_code=404, detail="执行命令不存在")
    if original.status not in {"failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="仅失败或已取消的命令可以重试")
    account = db.get(PlatformAccount, original.account_id) if original.account_id else None
    command = ExecutorCommand(
        executor_id=account.executor_id if account and account.executor_id else original.executor_id,
        account_id=original.account_id,
        publish_job_id=original.publish_job_id,
        kind=original.kind,
        payload=original.payload,
    )
    db.add(command)
    db.flush()
    write_audit(
        db,
        user=user,
        action="executor_command.retry",
        resource_type="executor_command",
        resource_id=command.id,
        detail={"source_command_id": original.id},
        request=request,
    )
    db.commit()
    db.refresh(command)
    return command_out(db, command)


@router.post("/commands/{command_id}/report", status_code=204)
def report_command(
    command_id: str,
    payload: CommandReport,
    db: Annotated[Session, Depends(get_db)],
    node: Annotated[ExecutorNode, Depends(authenticate_executor)],
) -> None:
    command = db.get(ExecutorCommand, command_id)
    if not command or command.executor_id != node.id:
        raise HTTPException(status_code=404, detail="执行命令不存在")
    if command.status != "running":
        raise HTTPException(status_code=409, detail="执行命令状态不可回报")
    command.status = payload.status
    command.result = payload.result
    command.error_message = payload.error_message
    command.requires_human_reason = payload.requires_human_reason
    command.completed_at = utc_now() if payload.status in {"completed", "partial", "failed", "cancelled"} else None

    if command.account_id and payload.status in {"completed", "partial"}:
        account_for_identity = db.get(PlatformAccount, command.account_id)
        if account_for_identity and (
            command.kind == "inspect_login_identity"
            or (command.kind == "collect_account" and isinstance(payload.result.get("identity"), dict))
        ):
            persist_login_observation(
                db,
                account=account_for_identity,
                command_id=command.id,
                result=payload.result,
            )

    if command.kind == "collect_account" and command.account_id:
        account = db.get(PlatformAccount, command.account_id)
        if account and payload.status in {"completed", "partial"}:
            metrics = payload.result.get("metrics", {})
            snapshot = db.scalar(
                select(AccountMetricSnapshot).where(
                    AccountMetricSnapshot.account_id == account.id,
                    AccountMetricSnapshot.snapshot_date == date.today(),
                )
            )
            if not snapshot:
                snapshot = AccountMetricSnapshot(account_id=account.id, snapshot_date=date.today())
                db.add(snapshot)
            for field in ("followers", "plays", "likes", "comments", "published_count"):
                setattr(snapshot, field, metrics.get(field))
            snapshot.raw_payload = payload.result.get("raw_payload", {})
            snapshot.collected_at = utc_now()
            if payload.result.get("raw_payload", {}).get("published_catalog_complete"):
                for existing_video in db.scalars(select(Video).where(Video.account_id == account.id)):
                    existing_video.is_published = False
            for video_payload in payload.result.get("videos", []):
                platform_video_id = str(video_payload.get("platform_video_id") or "").strip()
                title = str(video_payload.get("title") or "").strip()
                published_value = video_payload.get("published_at")
                if not platform_video_id or not title or not published_value:
                    continue
                try:
                    published_at = datetime.fromisoformat(str(published_value).replace("Z", "+00:00"))
                    if published_at.tzinfo:
                        published_at = published_at.astimezone(timezone.utc).replace(tzinfo=None)
                except ValueError:
                    continue
                video = db.scalar(
                    select(Video).where(
                        Video.account_id == account.id,
                        Video.platform_video_id == platform_video_id,
                    )
                )
                if not video:
                    video = Video(
                        account_id=account.id,
                        platform_video_id=platform_video_id,
                        title=title,
                        published_at=published_at,
                    )
                    db.add(video)
                    db.flush()
                video.title = title
                video.published_at = published_at
                video.platform_url = video_payload.get("platform_url")
                video.cover_url = video_payload.get("cover_url")
                for field in ("plays", "likes", "comments", "shares"):
                    setattr(video, field, video_payload.get(field))
                video.is_published = bool(video_payload.get("is_published", True))
                video.last_synced_at = utc_now()
                video.raw_payload = video_payload
                video_snapshot = db.scalar(
                    select(VideoMetricSnapshot).where(
                        VideoMetricSnapshot.video_id == video.id,
                        VideoMetricSnapshot.snapshot_date == date.today(),
                    )
                )
                if not video_snapshot:
                    video_snapshot = VideoMetricSnapshot(video_id=video.id, snapshot_date=date.today())
                    db.add(video_snapshot)
                for field in ("plays", "likes", "comments", "shares"):
                    setattr(video_snapshot, field, video_payload.get(field))
                video_snapshot.raw_payload = video_payload
                video_snapshot.collected_at = utc_now()
            account.last_synced_at = utc_now()
            account.consecutive_failures = 0
            account.health_status = HealthStatus.warning if payload.status == "partial" else HealthStatus.healthy
            account.login_valid = True
        elif account and payload.status == "failed":
            account.consecutive_failures += 1
            account.health_status = (
                HealthStatus.offline if account.consecutive_failures >= 3 else HealthStatus.warning
            )
            failure_text = " ".join(
                item for item in (payload.error_message, payload.requires_human_reason) if item
            )
            if any(keyword in failure_text for keyword in ("登录", "扫码", "验证码", "安全验证")):
                account.login_valid = False

    if command.kind == "collect_video" and command.account_id and payload.status in {"completed", "partial"}:
        target_id = str(command.payload.get("platform_video_id") or "")
        video_payload = next(
            (item for item in payload.result.get("videos", []) if str(item.get("platform_video_id")) == target_id),
            None,
        )
        video = db.scalar(
            select(Video).where(
                Video.account_id == command.account_id,
                Video.platform_video_id == target_id,
            )
        )
        if video and video_payload:
            video.is_published = bool(video_payload.get("is_published", True))
            video.last_synced_at = utc_now()
        if video and video_payload and video.is_published:
            video.title = str(video_payload.get("title") or video.title)
            video.platform_url = video_payload.get("platform_url") or video.platform_url
            video.cover_url = video_payload.get("cover_url") or video.cover_url
            for field in ("plays", "likes", "comments", "shares"):
                setattr(video, field, video_payload.get(field))
            video.raw_payload = video_payload
            video_snapshot = db.scalar(
                select(VideoMetricSnapshot).where(
                    VideoMetricSnapshot.video_id == video.id,
                    VideoMetricSnapshot.snapshot_date == date.today(),
                )
            )
            if not video_snapshot:
                video_snapshot = VideoMetricSnapshot(video_id=video.id, snapshot_date=date.today())
                db.add(video_snapshot)
            for field in ("plays", "likes", "comments", "shares"):
                setattr(video_snapshot, field, video_payload.get(field))
            video_snapshot.raw_payload = video_payload
            video_snapshot.collected_at = utc_now()

    if command.kind == "collect_interactions" and command.account_id:
        state = db.get(InteractionPollingState, command.account_id)
        if state:
            state.last_checked_at = utc_now()
        if payload.status == "failed":
            account = db.get(PlatformAccount, command.account_id)
            failure_text = " ".join(
                item for item in (payload.error_message, payload.requires_human_reason) if item
            )
            if account and any(keyword in failure_text for keyword in ("登录", "扫码", "验证码", "安全验证")):
                account.login_valid = False
        if payload.status in {"completed", "partial"}:
            comment_scan_complete = bool(payload.result.get("comment_scan_complete"))
            direct_message_scan_complete = bool(payload.result.get("direct_message_scan_complete"))
            is_xiaohongshu_web_dm_scan = (
                payload.result.get("private_message_scope") == "xiaohongshu_web_chat"
                or command.payload.get("platform") == "xiaohongshu"
            )
            comment_baseline = db.get(InteractionBaseline, (command.account_id, "comments"))
            direct_message_baseline = db.get(InteractionBaseline, (command.account_id, "direct_messages"))
            conversation_cursor_baseline = db.get(
                InteractionBaseline, (command.account_id, "direct_message_conversations")
            )
            for message in payload.result.get("messages", []):
                platform_message_id = str(message.get("platform_message_id") or "").strip()
                kind = str(message.get("interaction_type") or "")
                if not platform_message_id or kind not in {item.value for item in InteractionType}:
                    continue
                is_comment = kind in {InteractionType.comment.value, InteractionType.comment_reply.value}
                is_xiaohongshu_direct_message = (
                    kind == InteractionType.direct_message.value and is_xiaohongshu_web_dm_scan
                )
                if (
                    is_xiaohongshu_direct_message
                    and conversation_cursor_baseline is None
                    and not direct_message_scan_complete
                ):
                    continue
                if is_comment or is_xiaohongshu_direct_message:
                    exists = db.scalar(select(InteractionSeenItem.id).where(
                        InteractionSeenItem.account_id == command.account_id,
                        InteractionSeenItem.platform_message_id == platform_message_id,
                    ))
                    if not exists:
                        db.add(InteractionSeenItem(
                            account_id=command.account_id,
                            platform_message_id=platform_message_id,
                        ))
                else:
                    exists = db.scalar(select(InteractionMessage.id).where(
                        InteractionMessage.account_id == command.account_id,
                        InteractionMessage.platform_message_id == platform_message_id,
                    ))
                if exists:
                    continue
                if is_comment and comment_scan_complete and comment_baseline is None:
                    continue
                if is_xiaohongshu_direct_message and (
                    direct_message_baseline is None or conversation_cursor_baseline is None
                ):
                    continue
                occurred_at = utc_now()
                try:
                    occurred_at = datetime.fromisoformat(str(message.get("occurred_at") or "").replace("Z", "+00:00"))
                    if occurred_at.tzinfo:
                        occurred_at = occurred_at.astimezone(timezone.utc).replace(tzinfo=None)
                except ValueError:
                    pass
                db.add(InteractionMessage(
                    account_id=command.account_id,
                    platform_message_id=platform_message_id,
                    interaction_type=InteractionType(kind),
                    sender_name=str(message.get("sender_name") or "未知用户")[:160],
                    sender_avatar_url=message.get("sender_avatar_url"),
                    content=str(message.get("content") or "")[:5000],
                    subject_title=(str(message.get("subject_title"))[:300] if message.get("subject_title") else None),
                    platform_url=message.get("platform_url"),
                    occurred_at=occurred_at,
                    raw_payload=message.get("raw_payload") or {},
                ))
            if comment_scan_complete and comment_baseline is None:
                db.add(InteractionBaseline(account_id=command.account_id, baseline_kind="comments"))
            if direct_message_scan_complete and direct_message_baseline is None:
                db.add(InteractionBaseline(account_id=command.account_id, baseline_kind="direct_messages"))
            if (
                is_xiaohongshu_web_dm_scan
                and direct_message_scan_complete
                and conversation_cursor_baseline is None
            ):
                db.add(InteractionBaseline(
                    account_id=command.account_id,
                    baseline_kind="direct_message_conversations",
                ))
            if is_xiaohongshu_web_dm_scan and (
                direct_message_scan_complete or conversation_cursor_baseline is not None
            ):
                for item in payload.result.get("conversation_cursors", []):
                    conversation_id = str(item.get("conversation_id") or "").strip()[:200]
                    latest_marker = str(item.get("latest_marker") or "").strip()[:200]
                    latest_message_id = str(item.get("latest_message_id") or "").strip()[:200] or None
                    if not conversation_id or not latest_marker:
                        continue
                    cursor = db.get(
                        InteractionConversationCursor,
                        (command.account_id, conversation_id),
                    )
                    if cursor is None:
                        db.add(InteractionConversationCursor(
                            account_id=command.account_id,
                            conversation_id=conversation_id,
                            latest_marker=latest_marker,
                            latest_message_id=latest_message_id,
                        ))
                    else:
                        cursor.latest_marker = latest_marker
                        cursor.latest_message_id = latest_message_id

    if command.publish_job_id:
        job = db.get(PublishJob, command.publish_job_id)
        if job:
            if payload.status in {"completed", "waiting_human"}:
                job.status = JobStatus.waiting_confirmation
                job.progress = 92
                job.requires_human_reason = payload.requires_human_reason or "页面已填写，请运营人员检查后提交"
            else:
                job.status = JobStatus.failed
                job.error_message = payload.error_message or "执行端处理失败"
                job.requires_human_reason = payload.requires_human_reason
            task = get_task_or_404(db, job.task_id)
            task.status = recompute_task_status(task)
    db.commit()
