from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import ACTIVE_PLATFORMS, AccountArchive, AccountMetricSnapshot, JobStatus, PlatformAccount, PublishJob, PublishTask, Video
from ..schemas import CalendarDay, DashboardOut, DashboardStat, MetricPoint, PlatformSummary
from .serializers import account_out, task_out


def _sum_nullable(values: list[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def _video_content_type(video: Video) -> str:
    raw_payload = video.raw_payload or {}
    nested = raw_payload.get("raw_payload") if isinstance(raw_payload.get("raw_payload"), dict) else {}
    content_type = str(
        nested.get("content_type")
        or raw_payload.get("content_type")
        or ""
    ).lower()
    return "image" if content_type in {"image", "photo", "图文", "图片"} else "video"


def _snapshots_by_day(db: Session, target: date) -> list[AccountMetricSnapshot]:
    return list(db.scalars(select(AccountMetricSnapshot).where(AccountMetricSnapshot.snapshot_date == target)))


def _content_metrics(
    db: Session,
    account_ids: set[str],
    *,
    since: datetime,
    before: datetime | None = None,
) -> dict[str, int | None]:
    if not account_ids:
        return {
            "video_plays": None,
            "image_plays": None,
            "plays": None,
            "likes": None,
            "comments": None,
            "published_count": None,
        }
    query = select(Video).where(
        Video.account_id.in_(account_ids),
        Video.is_published.is_(True),
        Video.published_at >= since,
    )
    if before is not None:
        query = query.where(Video.published_at < before)
    videos = list(db.scalars(query))
    return {
        "video_plays": _sum_nullable([video.plays for video in videos if _video_content_type(video) == "video"]),
        "image_plays": _sum_nullable([video.plays for video in videos if _video_content_type(video) == "image"]),
        "plays": _sum_nullable([video.plays for video in videos]),
        "likes": _sum_nullable([video.likes for video in videos]),
        "comments": _sum_nullable([video.comments for video in videos]),
        "published_count": len(videos) if videos else None,
    }


def build_dashboard(db: Session, days: int = 7, account_id: str | None = None) -> DashboardOut:
    today = date.today()
    now = datetime.now()
    archived_ids = select(AccountArchive.account_id)
    account_query = select(PlatformAccount).where(~PlatformAccount.id.in_(archived_ids))
    if account_id:
        account_query = account_query.where(PlatformAccount.id == account_id)
    accounts = list(db.scalars(account_query))
    active_account_ids = {account.id for account in accounts}
    current = _snapshots_by_day(db, today)
    previous = _snapshots_by_day(db, today - timedelta(days=1))
    current_map = {item.account_id: item for item in current if item.account_id in active_account_ids}
    previous_map = {item.account_id: item for item in previous if item.account_id in active_account_ids}
    last_synced = max((account.last_synced_at for account in accounts if account.last_synced_at), default=None)
    window_start = datetime.combine(today - timedelta(days=days - 1), time.min)
    previous_window_start = window_start - timedelta(days=days)
    content_totals = _content_metrics(db, active_account_ids, since=window_start)
    previous_content_totals = _content_metrics(db, active_account_ids, since=previous_window_start, before=window_start)

    def total(source: dict[str, AccountMetricSnapshot], field: str) -> int | None:
        return _sum_nullable([getattr(snapshot, field) for snapshot in source.values()])

    def delta(field: str) -> int | None:
        current_value = total(current_map, field)
        previous_value = total(previous_map, field)
        if current_value is None or previous_value is None:
            return None
        return current_value - previous_value

    today_start = datetime.combine(today, time.min)
    tomorrow_start = today_start + timedelta(days=1)
    published_query = select(func.count()).select_from(Video).where(
        Video.published_at >= today_start,
        Video.published_at < tomorrow_start,
    )
    if account_id:
        published_query = published_query.where(Video.account_id == account_id)
    published_today = db.scalar(published_query) or 0
    stats = [
        DashboardStat(key="accounts", label="矩阵账号", value=len(accounts), delta=0, updated_at=last_synced),
        DashboardStat(key="followers", label="总粉丝量", value=total(current_map, "followers"), delta=delta("followers"), updated_at=last_synced),
        DashboardStat(
            key="videoPlays",
            label=f"近{days}日视频播放量",
            value=content_totals["video_plays"],
            delta=None if content_totals["video_plays"] is None or previous_content_totals["video_plays"] is None else content_totals["video_plays"] - previous_content_totals["video_plays"],
            updated_at=last_synced,
        ),
        DashboardStat(
            key="imagePlays",
            label=f"近{days}日图文播放量",
            value=content_totals["image_plays"],
            delta=None if content_totals["image_plays"] is None or previous_content_totals["image_plays"] is None else content_totals["image_plays"] - previous_content_totals["image_plays"],
            updated_at=last_synced,
        ),
        DashboardStat(
            key="likes",
            label=f"近{days}日点赞量",
            value=content_totals["likes"],
            delta=None if content_totals["likes"] is None or previous_content_totals["likes"] is None else content_totals["likes"] - previous_content_totals["likes"],
            updated_at=last_synced,
        ),
        DashboardStat(
            key="comments",
            label=f"近{days}日评论量",
            value=content_totals["comments"],
            delta=None if content_totals["comments"] is None or previous_content_totals["comments"] is None else content_totals["comments"] - previous_content_totals["comments"],
            updated_at=last_synced,
        ),
        DashboardStat(key="todayPublished", label="今日发布", value=published_today, delta=None, updated_at=now),
    ]

    platforms: list[PlatformSummary] = []
    for platform in ACTIVE_PLATFORMS:
        platform_accounts = [account for account in accounts if account.platform == platform]
        platform_account_ids = {account.id for account in platform_accounts}
        snapshots = [current_map[account.id] for account in platform_accounts if account.id in current_map]
        platform_content_totals = _content_metrics(db, platform_account_ids, since=window_start)
        platforms.append(
            PlatformSummary(
                platform=platform,
                accounts=len(platform_accounts),
                followers=_sum_nullable([item.followers for item in snapshots]),
                plays=platform_content_totals["plays"],
                video_plays=platform_content_totals["video_plays"],
                image_plays=platform_content_totals["image_plays"],
                likes=platform_content_totals["likes"],
                comments=platform_content_totals["comments"],
            )
        )

    trend: list[MetricPoint] = []
    for offset in range(days - 1, -1, -1):
        target = today - timedelta(days=offset)
        snapshots = _snapshots_by_day(db, target)
        if account_id:
            snapshots = [item for item in snapshots if item.account_id == account_id]
        trend.append(
            MetricPoint(
                date=target,
                followers=_sum_nullable([item.followers for item in snapshots]),
                plays=_sum_nullable([item.plays for item in snapshots]),
                likes=_sum_nullable([item.likes for item in snapshots]),
                comments=_sum_nullable([item.comments for item in snapshots]),
                published_count=_sum_nullable([item.published_count for item in snapshots]),
            )
        )

    calendar_map: dict[date, list[PublishTask]] = defaultdict(list)
    task_query = (
        select(PublishTask)
        .options(selectinload(PublishTask.jobs), selectinload(PublishTask.asset))
        .order_by(PublishTask.created_at.desc())
    )
    if account_id:
        task_query = task_query.where(PublishTask.jobs.any(PublishJob.account_id == account_id))
    tasks = list(db.scalars(task_query))
    for task in tasks:
        target = (task.scheduled_at or task.created_at).date()
        calendar_map[target].append(task)
    calendar = []
    for offset in range(-3, 4):
        target = today + timedelta(days=offset)
        day_tasks = calendar_map[target]
        if account_id:
            day_job_statuses = [
                [job.status for job in task.jobs if job.account_id == account_id]
                for task in day_tasks
            ]
            completed = sum(bool(statuses) and all(status == JobStatus.published for status in statuses) for statuses in day_job_statuses)
            failed = sum(any(status in {JobStatus.failed, JobStatus.cancelled} for status in statuses) for statuses in day_job_statuses)
        else:
            completed = sum(task.status == JobStatus.published for task in day_tasks)
            failed = sum(task.status in {JobStatus.failed, JobStatus.partial_success} for task in day_tasks)
        calendar.append(CalendarDay(date=target, count=len(day_tasks), completed=completed, failed=failed))

    health_rank = {"offline": 0, "warning": 1, "healthy": 2}
    sorted_accounts = sorted(accounts, key=lambda item: (health_rank[item.health_status.value], item.display_name))
    return DashboardOut(
        stats=stats,
        platforms=platforms,
        trend=trend,
        calendar=calendar,
        recent_tasks=[task_out(db, task) for task in tasks[:6]],
        account_health=[account_out(db, account) for account in sorted_accounts[:8]],
    )
