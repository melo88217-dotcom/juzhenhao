from datetime import datetime, timedelta, timezone
import random

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import ACTIVE_PLATFORMS, AccountArchive, AccountMetricSnapshot, ExecutorCommand, InteractionPollingState, JobStatus, Platform, PlatformAccount, PublishJob, PublishTask, Video, utc_now


INTERACTION_INTERVAL_MINUTES = 180
INTERACTION_JITTER_MINUTES = 8
INTERACTION_PLATFORMS = (Platform.douyin, Platform.wechat_channels, Platform.kuaishou)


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
    current = now or utc_now()
    configured_times = sorted(set(schedule_times or [f"{sync_hour:02d}:00"]))
    current_time = current.strftime("%H:%M")
    due_times = [value for value in configured_times if value <= current_time]
    if not due_times:
        return 0

    target_date = current.date()
    due_time = due_times[-1]
    schedule_key = f"{target_date.isoformat()}@{due_time}"
    synced_account_ids: set[str] = set()
    if schedule_times is None:
        synced_account_ids = set(
            db.scalars(
                select(AccountMetricSnapshot.account_id).where(
                    AccountMetricSnapshot.snapshot_date == target_date
                )
            )
        )
    queued_account_ids: set[str | None] = set()
    for command in db.scalars(
        select(ExecutorCommand).where(ExecutorCommand.kind == "collect_account")
    ):
        is_active = command.status in {"queued", "running"}
        is_today_daily = (
            command.payload.get("trigger") == "daily"
            and (
                command.payload.get("schedule_key") == schedule_key
                or (
                    schedule_times is None
                    and command.payload.get("target_date") == target_date.isoformat()
                )
            )
        )
        if is_active or is_today_daily:
            queued_account_ids.add(command.account_id)

    queued = 0
    archived_ids = select(AccountArchive.account_id)
    for account in db.scalars(
        select(PlatformAccount).where(
            ~PlatformAccount.id.in_(archived_ids),
            PlatformAccount.platform.in_(ACTIVE_PLATFORMS),
        )
    ):
        if account.id in synced_account_ids or account.id in queued_account_ids:
            continue
        latest_video_id = db.scalar(
            select(Video.platform_video_id)
            .where(
                Video.account_id == account.id,
                Video.is_published.is_(True),
                Video.last_synced_at.is_not(None),
            )
            .order_by(Video.published_at.desc())
            .limit(1)
        )
        db.add(
            ExecutorCommand(
                executor_id=account.executor_id,
                account_id=account.id,
                kind="collect_account",
                payload={
                    "platform": account.platform.value,
                    "account_id": account.id,
                    "trigger": "daily",
                    "target_date": target_date.isoformat(),
                    "schedule_key": schedule_key,
                    "recent_video_limit": 30,
                    "latest_known_video_id": latest_video_id,
                    "requested_at": current.isoformat(),
                },
            )
        )
        queued += 1
    db.flush()
    return queued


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
            payload={
                "platform": account.platform.value,
                "account_id": account.id,
                "types": ["direct_message", "comment", "comment_reply"],
                "requested_at": current.isoformat(),
            },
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
    business_clock = local_now or datetime.now()
    return {
        "publish_jobs": enqueue_due_publish_jobs(db, now=current),
        "account_syncs": enqueue_daily_account_sync(
            db,
            now=business_clock,
            sync_hour=sync_hour,
            schedule_times=schedule_times,
        ) if collection_enabled else 0,
        "interaction_checks": enqueue_due_interaction_checks(db, now=current),
    }
