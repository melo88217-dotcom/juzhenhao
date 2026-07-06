from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import ACTIVE_PLATFORMS, AccountArchive, AccountMetricSnapshot, JobStatus, PlatformAccount, PublishTask, Video
from ..schemas import CalendarDay, DashboardOut, DashboardStat, MetricPoint, PlatformSummary
from .serializers import account_out, task_out


def _sum_nullable(values: list[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def _snapshots_by_day(db: Session, target: date) -> list[AccountMetricSnapshot]:
    return list(db.scalars(select(AccountMetricSnapshot).where(AccountMetricSnapshot.snapshot_date == target)))


def build_dashboard(db: Session, days: int = 7) -> DashboardOut:
    today = date.today()
    now = datetime.now()
    archived_ids = select(AccountArchive.account_id)
    accounts = list(db.scalars(select(PlatformAccount).where(~PlatformAccount.id.in_(archived_ids))))
    active_account_ids = {account.id for account in accounts}
    current = _snapshots_by_day(db, today)
    previous = _snapshots_by_day(db, today - timedelta(days=1))
    current_map = {item.account_id: item for item in current if item.account_id in active_account_ids}
    previous_map = {item.account_id: item for item in previous if item.account_id in active_account_ids}
    last_synced = max((account.last_synced_at for account in accounts if account.last_synced_at), default=None)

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
    published_today = db.scalar(
        select(func.count()).select_from(Video).where(
            Video.published_at >= today_start,
            Video.published_at < tomorrow_start,
        )
    ) or 0
    stats = [
        DashboardStat(key="accounts", label="矩阵账号", value=len(accounts), delta=0, updated_at=last_synced),
        DashboardStat(key="followers", label="总粉丝量", value=total(current_map, "followers"), delta=delta("followers"), updated_at=last_synced),
        DashboardStat(key="plays", label="累计播放量", value=total(current_map, "plays"), delta=delta("plays"), updated_at=last_synced),
        DashboardStat(key="likes", label="累计点赞量", value=total(current_map, "likes"), delta=delta("likes"), updated_at=last_synced),
        DashboardStat(key="comments", label="累计评论量", value=total(current_map, "comments"), delta=delta("comments"), updated_at=last_synced),
        DashboardStat(key="todayPublished", label="今日发布", value=published_today, delta=None, updated_at=now),
    ]

    platforms: list[PlatformSummary] = []
    for platform in ACTIVE_PLATFORMS:
        platform_accounts = [account for account in accounts if account.platform == platform]
        snapshots = [current_map[account.id] for account in platform_accounts if account.id in current_map]
        platforms.append(
            PlatformSummary(
                platform=platform,
                accounts=len(platform_accounts),
                followers=_sum_nullable([item.followers for item in snapshots]),
                plays=_sum_nullable([item.plays for item in snapshots]),
                likes=_sum_nullable([item.likes for item in snapshots]),
                comments=_sum_nullable([item.comments for item in snapshots]),
            )
        )

    trend: list[MetricPoint] = []
    for offset in range(days - 1, -1, -1):
        target = today - timedelta(days=offset)
        snapshots = _snapshots_by_day(db, target)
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
    tasks = list(
        db.scalars(
            select(PublishTask)
            .options(selectinload(PublishTask.jobs), selectinload(PublishTask.asset))
            .order_by(PublishTask.created_at.desc())
        )
    )
    for task in tasks:
        target = (task.scheduled_at or task.created_at).date()
        calendar_map[target].append(task)
    calendar = []
    for offset in range(-3, 4):
        target = today + timedelta(days=offset)
        day_tasks = calendar_map[target]
        calendar.append(
            CalendarDay(
                date=target,
                count=len(day_tasks),
                completed=sum(task.status == JobStatus.published for task in day_tasks),
                failed=sum(task.status in {JobStatus.failed, JobStatus.partial_success} for task in day_tasks),
            )
        )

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
