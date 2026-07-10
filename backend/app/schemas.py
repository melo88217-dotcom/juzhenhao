from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import ACTIVE_PLATFORMS, HealthStatus, InteractionType, JobStatus, Platform, Role


def reject_inactive_platform(value: Platform | None) -> Platform | None:
    if value is not None and value not in ACTIVE_PLATFORMS:
        raise ValueError("该平台已停用，不能新建或修改账号")
    return value


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(ORMModel):
    id: str
    username: str
    display_name: str
    role: Role


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    role: Role


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MetricPoint(BaseModel):
    date: date
    followers: int | None = None
    plays: int | None = None
    likes: int | None = None
    comments: int | None = None
    published_count: int | None = None
    scopes: dict[str, str] = Field(default_factory=dict)


class AccountOut(ORMModel):
    id: str
    platform: Platform
    handle: str
    display_name: str
    avatar_url: str | None
    group_name: str
    project_name: str
    owner_name: str
    executor_id: str | None
    executor_name: str | None = None
    executor_status: str = "unbound"
    tags: list[str]
    health_status: HealthStatus
    login_valid: bool
    consecutive_failures: int
    last_synced_at: datetime | None
    created_at: datetime
    archived: bool = False
    archived_at: datetime | None = None
    latest_metrics: MetricPoint | None = None


class AccountCreate(BaseModel):
    platform: Platform
    handle: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=120)
    group_name: str = "默认分组"
    project_name: str = "品牌矩阵"
    owner_name: str = "未分配"
    executor_id: str | None = None
    tags: list[str] = Field(default_factory=list)

    _active_platform = field_validator("platform")(reject_inactive_platform)


class AccountUpdate(BaseModel):
    platform: Platform | None = None
    handle: str | None = Field(default=None, min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    group_name: str | None = Field(default=None, min_length=1, max_length=80)
    project_name: str | None = Field(default=None, min_length=1, max_length=120)
    owner_name: str | None = Field(default=None, max_length=80)
    executor_id: str | None = None
    tags: list[str] | None = None

    _active_platform = field_validator("platform")(reject_inactive_platform)


class AccountDetail(AccountOut):
    snapshots: list[MetricPoint]


class AccountExecutorBind(BaseModel):
    executor_id: str | None = None


class VideoOut(ORMModel):
    id: str
    account_id: str
    platform_video_id: str
    title: str
    cover_url: str | None
    platform_url: str | None
    published_at: datetime
    plays: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    is_published: bool
    last_synced_at: datetime | None
    account_name: str | None = None
    platform: Platform | None = None


class InteractionOut(ORMModel):
    id: str
    account_id: str
    platform_message_id: str
    interaction_type: InteractionType
    sender_name: str
    sender_avatar_url: str | None
    content: str
    subject_title: str | None
    platform_url: str | None
    occurred_at: datetime
    collected_at: datetime
    is_read: bool
    account_name: str | None = None
    platform: Platform | None = None


class InteractionSummary(BaseModel):
    unread: int
    total: int


class AssetOut(ORMModel):
    id: str
    title: str
    description: str
    video_path: str
    cover_path: str | None
    file_size: int
    duration_seconds: float | None
    created_at: datetime


class PublishJobOut(ORMModel):
    id: str
    account_id: str
    status: JobStatus
    progress: int
    platform_url: str | None
    error_message: str | None
    requires_human_reason: str | None
    started_at: datetime | None
    completed_at: datetime | None
    account_name: str | None = None
    platform: Platform | None = None


class PublishTaskOut(ORMModel):
    id: str
    name: str
    asset_id: str
    status: JobStatus
    scheduled_at: datetime | None
    platform_overrides: dict[str, Any]
    created_at: datetime
    asset: AssetOut
    jobs: list[PublishJobOut]


class PublishTaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    asset_id: str
    account_ids: list[str] = Field(min_length=1)
    scheduled_at: datetime | None = None
    platform_overrides: dict[str, Any] = {}


class PublishJobConfirm(BaseModel):
    platform_url: str | None = Field(default=None, max_length=500, pattern=r"^https?://")


class PlatformSummary(BaseModel):
    platform: Platform
    accounts: int
    followers: int | None
    plays: int | None
    video_plays: int | None = None
    image_plays: int | None = None
    likes: int | None
    comments: int | None


class DashboardStat(BaseModel):
    key: str
    label: str
    value: int | float | None
    delta: int | float | None
    format: str = "number"
    updated_at: datetime | None


class CalendarDay(BaseModel):
    date: date
    count: int
    completed: int
    failed: int


class DashboardOut(BaseModel):
    stats: list[DashboardStat]
    platforms: list[PlatformSummary]
    trend: list[MetricPoint]
    calendar: list[CalendarDay]
    recent_tasks: list[PublishTaskOut]
    account_health: list[AccountOut]


class ExecutorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ExecutorOut(ORMModel):
    id: str
    name: str
    enabled: bool
    hostname: str
    version: str
    status: str
    capabilities: list[str]
    last_heartbeat_at: datetime | None
    created_at: datetime


class ExecutorCreated(ExecutorOut):
    token: str


class PairingCodeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class PairingCodeOut(BaseModel):
    code: str
    expires_at: datetime


class ExecutorPairIn(BaseModel):
    code: str = Field(min_length=8, max_length=8)
    hostname: str = Field(min_length=1, max_length=160)


class HeartbeatIn(BaseModel):
    hostname: str
    version: str = "0.1.0"
    capabilities: list[str] = []


class CommandOut(ORMModel):
    id: str
    executor_id: str | None
    account_id: str | None
    publish_job_id: str | None
    kind: str
    status: str
    payload: dict[str, Any]
    result: dict[str, Any]
    error_message: str | None
    requires_human_reason: str | None
    created_at: datetime
    claimed_at: datetime | None
    completed_at: datetime | None
    account_name: str | None = None
    executor_name: str | None = None


class CommandReport(BaseModel):
    status: str
    result: dict[str, Any] = {}
    error_message: str | None = None
    requires_human_reason: str | None = None


class CollectionScheduleUpdate(BaseModel):
    enabled: bool
    timezone: str = Field(min_length=1, max_length=80)
    times: list[str] = Field(min_length=1, max_length=8)

    @field_validator("times")
    @classmethod
    def validate_times(cls, values: list[str]) -> list[str]:
        normalized = sorted(set(values))
        for value in normalized:
            try:
                hour_text, minute_text = value.split(":", 1)
                hour, minute = int(hour_text), int(minute_text)
            except (ValueError, AttributeError) as exc:
                raise ValueError("采集时间必须使用 HH:MM 格式") from exc
            if not (0 <= hour <= 23 and 0 <= minute <= 59) or value != f"{hour:02d}:{minute:02d}":
                raise ValueError("采集时间必须使用 HH:MM 格式")
        return normalized


class CollectionScheduleOut(CollectionScheduleUpdate):
    next_run_at: datetime | None
    updated_at: datetime


class RuntimeStatus(BaseModel):
    app_env: str
    data_mode: str
    seed_demo_data: bool


class AuditOut(ORMModel):
    id: str
    user_id: str | None
    action: str
    resource_type: str
    resource_id: str | None
    detail: dict[str, Any]
    ip_address: str | None
    created_at: datetime
