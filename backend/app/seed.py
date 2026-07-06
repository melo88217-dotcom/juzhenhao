import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import get_settings
from .models import (
    AccountMetricSnapshot,
    Asset,
    HealthStatus,
    JobStatus,
    Platform,
    PlatformAccount,
    PublishJob,
    PublishTask,
    Role,
    User,
    Video,
    VideoMetricSnapshot,
)


PLATFORM_NAMES = {
    Platform.douyin: "抖音",
    Platform.wechat_channels: "视频号",
    Platform.xiaohongshu: "小红书",
    Platform.kuaishou: "快手",
}


def ensure_admin(db: Session) -> None:
    settings = get_settings()
    if not settings.bootstrap_admin_password:
        return
    existing = db.scalar(select(User).where(User.username == settings.bootstrap_admin_username))
    if existing:
        return
    db.add(
        User(
            username=settings.bootstrap_admin_username,
            password_hash=hash_password(settings.bootstrap_admin_password),
            display_name="系统管理员",
            role=Role.super_admin,
        )
    )
    db.commit()


def seed_demo(db: Session) -> None:
    settings = get_settings()
    if not settings.seed_demo_data:
        return
    if (db.scalar(select(func.count()).select_from(PlatformAccount)) or 0) > 0:
        return

    rng = random.Random(20260628)
    account_specs = [
        (Platform.douyin, "致雅空间美学", "空间设计", "林悦"),
        (Platform.douyin, "致雅装修日记", "装修案例", "陈然"),
        (Platform.douyin, "长春设计师阿雅", "设计师IP", "林悦"),
        (Platform.wechat_channels, "致雅传媒", "品牌官方", "赵宁"),
        (Platform.wechat_channels, "雅居案例库", "装修案例", "赵宁"),
        (Platform.xiaohongshu, "致雅家的灵感", "空间设计", "周可"),
        (Platform.xiaohongshu, "长春装修不踩坑", "装修知识", "周可"),
        (Platform.xiaohongshu, "软装师小致", "设计师IP", "周可"),
        (Platform.kuaishou, "致雅工地实拍", "工地纪实", "王衡"),
        (Platform.kuaishou, "老王聊装修", "装修知识", "王衡"),
    ]
    accounts: list[PlatformAccount] = []
    today = date.today()
    now = datetime.now()

    for index, (platform, name, group, owner) in enumerate(account_specs):
        health = HealthStatus.warning if index in {6, 9} else HealthStatus.healthy
        account = PlatformAccount(
            platform=platform,
            handle=f"zhiyamedia_{index + 1:02d}",
            display_name=name,
            group_name=group,
            project_name="致雅品牌矩阵",
            owner_name=owner,
            tags=[group, PLATFORM_NAMES[platform]],
            health_status=health,
            login_valid=index != 9,
            consecutive_failures=2 if index == 9 else (1 if index == 6 else 0),
            last_synced_at=now - timedelta(minutes=20 + index * 7),
        )
        db.add(account)
        db.flush()
        accounts.append(account)

        base_followers = rng.randint(3200, 18500)
        base_plays = rng.randint(180000, 980000)
        base_likes = rng.randint(12000, 76000)
        base_comments = rng.randint(800, 6200)
        follower_growth = rng.randint(12, 55)
        play_growth = rng.randint(1800, 8200)
        like_growth = rng.randint(90, 420)
        comment_growth = rng.randint(8, 34)
        for day_offset in range(30, -1, -1):
            growth_day = 30 - day_offset
            snapshot_day = today - timedelta(days=day_offset)
            followers = base_followers + growth_day * follower_growth
            plays = base_plays + growth_day * play_growth
            likes = base_likes + growth_day * like_growth
            comments = base_comments + growth_day * comment_growth
            # One unavailable metric demonstrates that null is not silently converted to zero.
            comments_value = None if platform == Platform.wechat_channels and index == 4 else comments
            db.add(
                AccountMetricSnapshot(
                    account_id=account.id,
                    snapshot_date=snapshot_day,
                    followers=followers,
                    plays=plays,
                    likes=likes,
                    comments=comments_value,
                    published_count=rng.randint(0, 2),
                    raw_payload={"source": "demo", "platform": platform.value},
                    collected_at=datetime.combine(snapshot_day, time(hour=6, minute=15)),
                )
            )

        for video_index in range(5):
            published_at = now - timedelta(days=rng.randint(0, 24), hours=rng.randint(0, 18))
            plays = rng.randint(3500, 168000)
            likes = max(30, int(plays * rng.uniform(0.025, 0.12)))
            comments = max(3, int(likes * rng.uniform(0.025, 0.09)))
            video = Video(
                account_id=account.id,
                platform_video_id=f"{platform.value}-{index}-{video_index}",
                title=[
                    "120㎡老房改造，客厅终于不再拥挤",
                    "装修开工前一定要确认的5件事",
                    "小户型显大的真正关键，不只是留白",
                    "木作进场第7天，现场细节公开",
                    "同一套房，软装前后差别有多大",
                ][video_index],
                published_at=published_at,
                plays=plays,
                likes=likes,
                comments=comments,
                platform_url=f"https://example.invalid/{platform.value}/{index}/{video_index}",
                raw_payload={"source": "demo"},
            )
            db.add(video)
            db.flush()
            elapsed_days = (today - published_at.date()).days
            for snapshot_offset in range(min(3, elapsed_days + 1)):
                snapshot_day = published_at.date() + timedelta(days=snapshot_offset)
                db.add(
                    VideoMetricSnapshot(
                        video_id=video.id,
                        snapshot_date=snapshot_day,
                        plays=int(plays * (snapshot_offset + 1) / 3),
                        likes=int(likes * (snapshot_offset + 1) / 3),
                        comments=int(comments * (snapshot_offset + 1) / 3),
                        raw_payload={"source": "demo"},
                    )
                )

    asset = Asset(
        title="夏日空间改造案例",
        description="自然光、原木与留白，让日常重新舒展。",
        video_path="demo/space-renovation.mp4",
        cover_path="demo/space-renovation.jpg",
        file_size=84_210_432,
        duration_seconds=47.5,
    )
    db.add(asset)
    db.flush()

    for task_index in range(5):
        task = PublishTask(
            name=["夏日空间改造", "工地巡检第12期", "软装避坑指南", "一周案例合集", "设计师说动线"][task_index],
            asset_id=asset.id,
            status=[JobStatus.published, JobStatus.waiting_confirmation, JobStatus.running, JobStatus.failed, JobStatus.pending][task_index],
            scheduled_at=now + timedelta(days=task_index - 2, hours=task_index),
            platform_overrides={},
            created_at=now - timedelta(days=task_index),
        )
        db.add(task)
        db.flush()
        for account in accounts[task_index : task_index + 3]:
            status_value = task.status
            db.add(
                PublishJob(
                    task_id=task.id,
                    account_id=account.id,
                    status=status_value,
                    progress={
                        JobStatus.published: 100,
                        JobStatus.waiting_confirmation: 92,
                        JobStatus.running: 56,
                        JobStatus.failed: 34,
                        JobStatus.pending: 0,
                    }[status_value],
                    error_message="登录状态已失效，请重新扫码" if status_value == JobStatus.failed else None,
                    requires_human_reason="请检查封面和话题后确认发布" if status_value == JobStatus.waiting_confirmation else None,
                    completed_at=now - timedelta(hours=2) if status_value == JobStatus.published else None,
                )
            )
    db.commit()


def initialize_database(db: Session) -> None:
    ensure_admin(db)
    seed_demo(db)
