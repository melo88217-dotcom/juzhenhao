from datetime import datetime, timedelta, timezone
import random

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import (
    ACTIVE_PLATFORMS,
    AccountArchive,
    ExecutorCommand,
    InteractionBaseline,
    InteractionConversationCursor,
    InteractionPollingState,
    JobStatus,
    Platform,
    PlatformAccount,
    PublishJob,
    PublishTask,
    utc_now,
)


INTERACTION_INTERVAL_MINUTES = 60
INTERACTION_JITTER_MINUTES = 5
INTERACTION_PLATFORMS = (
    Platform.douyin,
    Platform.wechat_channels,
    Platform.xiaohongshu,
    Platform.kuaishou,
)


def build_interaction_payload(
    db: Session,
    account: PlatformAccount,
    *,
    requested_at: datetime | None = None,
) -> dict:
    current = requested_at or utc_now()
    requested_types = (
        ["direct_message"]
        if account.platform == Platform.xiaohongshu
        else ["direct_message", "comment", "comment_reply"]
    )
    payload: dict = {
        "platform": account.platform.value,
        "account_id": account.id,
        "types": requested_types,
        "requested_at": current.isoformat(),
    }
    if account.platform == Platform.xiaohongshu:
        cursors = db.scalars(
            select(InteractionConversationCursor).where(
                InteractionConversationCursor.account_id == account.id
            )
        )
        payload["conversation_cursors"] = {
            cursor.conversation_id: {
                "latest_marker": cursor.latest_marker,
                "latest_message_id": cursor.latest_message_id,
            }
            for cursor in cursors
        }
        payload["direct_message_baseline_established"] = db.get(
            InteractionBaseline, (account.id, "direct_messages")
        ) is not None
        payload["conversation_cursor_baseline_established"] = db.get(
            InteractionBaseline, (account.id, "direct_message_conversations")
        ) is not None
    return payload


def build_publish_payload(task: PublishTask, account: PlatformAccount) -> dict:
    override = task.platform_overrides.get(account.platform.value, {})
    return {
        "platform": account.platform.value,
        "account_id": account.id,
        "asset": {
            "id": task.asset.id,
            "title": override.get("title") or task.asset.title,
            "description": override.get("description") or task.asset.description,
            "video_download_url": f"/executors/assets/{task.asset.id}/video",
            "cover_download_url": f"/executors/assets/{task.asset.id}/cover" if task.asset.cover_path else None,
            "topics": override.get("topics", []),
        },
        "scheduled_at": task.scheduled_at.isoformat() if task.scheduled_at else None,
        "requires_final_confirmation": True,
    }


def normalize_scheduled_at(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def enqueue_publish_job(
    db: Session,
    *,
    task: PublishTask,
    job: PublishJob,
    account: PlatformAccount,
) -> ExecutorCommand:
    command = ExecutorCommand(
        executor_id=account.executor_id,
        account_id=account.id,
        publish_job_id=job.id,
        kind="prepare_publish",
        payload=build_publish_payload(task, account),
    )
    db.add(command)
    return command


def enqueue_due_publish_jobs(db: Session, *, now: datetime | None = None) -> int:
    due_at = now or utc_now()
    tasks = db.scalars(
        select(PublishTask)
        .where(PublishTask.scheduled_at.is_not(None), PublishTask.scheduled_at <= due_at)
        .options(selectinload(PublishTask.asset), selectinload(PublishTask.jobs))
    )
    queued = 0
    for task in tasks:
        for job in task.jobs:
            if job.status != JobStatus.pending:
                continue
            existing_command = db.scalar(
                select(ExecutorCommand.id).where(
                    ExecutorCommand.publish_job_id == job.id,
                    ExecutorCommand.kind == "prepare_publish",
                )
            )
            if existing_command:
                continue
            account = db.get(PlatformAccount, job.account_id)
            if not account:
                job.status = JobStatus.failed
                job.error_message = "发布账号已不存在"
                continue
            enqueue_publish_job(db, task=task, job=job, account=account)
            queued += 1
    db.flush()
    return queued


def enqueue_daily_account_sync(
    db: Session,
    *,
    now: datetime | None = None,
    sync_hour: int = 6,
    schedule_times: list[str] | None = None,
) -> int:
    """Compatibility entrypoint: account/video metric polling is intentionally disabled."""
    return 0


def enqueue_due_interaction_checks(
    db: Session,
    *,
    now: datetime | None = None,
    random_seconds=None,
) -> int:
    """Queue one low-frequency inbox check per eligible account."""
    current = now or utc_now()
    jitter = random_seconds or (lambda: random.randint(0, INTERACTION_JITTER_MINUTES * 60))
    archived_ids = select(AccountArchive.account_id)
    queued = 0
    accounts = db.scalars(select(PlatformAccount).where(
        ~PlatformAccount.id.in_(archived_ids),
        PlatformAccount.platform.in_(INTERACTION_PLATFORMS),
        PlatformAccount.executor_id.is_not(None),
        PlatformAccount.login_valid.is_(True),
    ))
    for account in accounts:
        state = db.get(InteractionPollingState, account.id)
        if not state:
            db.add(InteractionPollingState(
                account_id=account.id,
                next_check_at=current + timedelta(seconds=jitter()),
            ))
            continue
        if state.next_check_at > current:
            continue
        active = db.scalar(select(ExecutorCommand.id).where(
            ExecutorCommand.account_id == account.id,
            ExecutorCommand.kind == "collect_interactions",
            ExecutorCommand.status.in_(("queued", "running")),
        ))
        if active:
            continue
        db.add(ExecutorCommand(
            executor_id=account.executor_id,
            account_id=account.id,
            kind="collect_interactions",
            payload=build_interaction_payload(db, account, requested_at=current),
        ))
        state.next_check_at = current + timedelta(
            minutes=INTERACTION_INTERVAL_MINUTES,
            seconds=jitter(),
        )
        queued += 1
    db.flush()
    return queued


def run_scheduler_tick(
    db: Session,
    *,
    now: datetime | None = None,
    local_now: datetime | None = None,
    sync_hour: int = 6,
    schedule_times: list[str] | None = None,
    collection_enabled: bool = True,
) -> dict[str, int]:
    current = now or utc_now()
    return {
        "publish_jobs": enqueue_due_publish_jobs(db, now=current),
        # Historical account/video metrics remain readable, but are no longer polled.
        "account_syncs": 0,
        "interaction_checks": enqueue_due_interaction_checks(db, now=current) if collection_enabled else 0,
    }
