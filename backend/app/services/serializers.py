from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AccountArchive, AccountMetricSnapshot, ExecutorNode, HealthStatus, PlatformAccount, PublishJob, PublishTask, Video
from ..schemas import AccountOut, MetricPoint, PublishJobOut, PublishTaskOut, VideoOut
from .executor_status import is_executor_online


def _video_content_type(video: Video) -> str:
    raw_payload = video.raw_payload or {}
    nested = raw_payload.get("raw_payload") if isinstance(raw_payload.get("raw_payload"), dict) else {}
    content_type = str(
        nested.get("content_type")
        or raw_payload.get("content_type")
        or ""
    ).lower()
    return "image" if content_type in {"image", "photo", "图文", "图片"} else "video"


def _sum_nullable(values: list[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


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
        videos = list(db.scalars(select(Video).where(Video.account_id == account.id, Video.is_published.is_(True))))
        video_plays = _sum_nullable([video.plays for video in videos if _video_content_type(video) == "video"])
        image_plays = _sum_nullable([video.plays for video in videos if _video_content_type(video) == "image"])
        content_plays = _sum_nullable([video_plays, image_plays])
        content_likes = _sum_nullable([video.likes for video in videos])
        content_comments = _sum_nullable([video.comments for video in videos])
        scopes = dict((latest.raw_payload or {}).get("metric_scopes", {}))
        if latest.plays is None and content_plays is not None:
            scopes["plays"] = "published_works_sum"
        if latest.likes is None and content_likes is not None:
            scopes["likes"] = "published_works_sum"
        if latest.comments is None and content_comments is not None:
            scopes["comments"] = "published_works_sum"
        if latest.published_count is None and videos:
            scopes["published_count"] = "published_works_sum"
        metrics = MetricPoint(
            date=latest.snapshot_date,
            followers=latest.followers,
            plays=latest.plays if latest.plays is not None else content_plays,
            likes=latest.likes if latest.likes is not None else content_likes,
            comments=latest.comments if latest.comments is not None else content_comments,
            published_count=latest.published_count if latest.published_count is not None else (len(videos) if videos else None),
            scopes=scopes,
        )
    exposed_health_status = account.health_status
    health_value = account.health_status.value if hasattr(account.health_status, "value") else str(account.health_status)
    if (
        health_value == "warning"
        and account.login_valid
        and db.scalar(select(Video.id).where(Video.account_id == account.id, Video.is_published.is_(True)).limit(1))
    ):
        exposed_health_status = HealthStatus.healthy
    return AccountOut.model_validate(account).model_copy(
        update={
            "latest_metrics": metrics,
            "archived": archive is not None,
            "archived_at": archive.archived_at if archive else None,
            "executor_name": executor.name if executor else None,
            "executor_status": "online" if is_executor_online(executor) else ("offline" if executor else "unbound"),
            "health_status": exposed_health_status,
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
