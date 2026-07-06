from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AccountArchive, AccountMetricSnapshot, ExecutorNode, PlatformAccount, PublishJob, PublishTask, Video
from ..schemas import AccountOut, MetricPoint, PublishJobOut, PublishTaskOut, VideoOut
from .executor_status import is_executor_online


def account_out(db: Session, account: PlatformAccount) -> AccountOut:
    archive = db.get(AccountArchive, account.id)
    executor = db.get(ExecutorNode, account.executor_id) if account.executor_id else None
    latest = db.scalar(
        select(AccountMetricSnapshot)
        .where(AccountMetricSnapshot.account_id == account.id)
        .order_by(AccountMetricSnapshot.snapshot_date.desc())
        .limit(1)
    )
    metrics = None
    if latest:
        metrics = MetricPoint(
            date=latest.snapshot_date,
            followers=latest.followers,
            plays=latest.plays,
            likes=latest.likes,
            comments=latest.comments,
            published_count=latest.published_count,
            scopes=(latest.raw_payload or {}).get("metric_scopes", {}),
        )
    return AccountOut.model_validate(account).model_copy(
        update={
            "latest_metrics": metrics,
            "archived": archive is not None,
            "archived_at": archive.archived_at if archive else None,
            "executor_name": executor.name if executor else None,
            "executor_status": "online" if is_executor_online(executor) else ("offline" if executor else "unbound"),
        }
    )


def video_out(db: Session, video: Video) -> VideoOut:
    account = db.get(PlatformAccount, video.account_id)
    return VideoOut.model_validate(video).model_copy(
        update={
            "account_name": account.display_name if account else None,
            "platform": account.platform if account else None,
        }
    )


def job_out(db: Session, job: PublishJob) -> PublishJobOut:
    account = db.get(PlatformAccount, job.account_id)
    return PublishJobOut.model_validate(job).model_copy(
        update={
            "account_name": account.display_name if account else None,
            "platform": account.platform if account else None,
        }
    )


def task_out(db: Session, task: PublishTask) -> PublishTaskOut:
    payload = PublishTaskOut.model_validate(task)
    return payload.model_copy(update={"jobs": [job_out(db, job) for job in task.jobs]})
