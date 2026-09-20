from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def uuid4_str() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    """UTC stored as a naive timestamp for cross-database compatibility."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Role(str, enum.Enum):
    super_admin = "super_admin"
    manager = "manager"
    operator = "operator"
    viewer = "viewer"


class Platform(str, enum.Enum):
    douyin = "douyin"
    wechat_channels = "wechat_channels"
    xiaohongshu = "xiaohongshu"
    kuaishou = "kuaishou"
    bilibili = "bilibili"


# Bilibili remains in the persisted enum so historical rows can still be read,
# but it is no longer offered for new accounts or new work.
ACTIVE_PLATFORMS = (
    Platform.douyin,
    Platform.wechat_channels,
    Platform.xiaohongshu,
    Platform.kuaishou,
)


class HealthStatus(str, enum.Enum):
    healthy = "healthy"
    warning = "warning"
    offline = "offline"


class JobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    waiting_confirmation = "waiting_confirmation"
    published = "published"
    partial_success = "partial_success"
    failed = "failed"
    cancelled = "cancelled"


class InteractionType(str, enum.Enum):
    direct_message = "direct_message"
    comment = "comment"
    comment_reply = "comment_reply"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[Role] = mapped_column(Enum(Role), default=Role.operator)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PlatformAccount(Base):
    __tablename__ = "platform_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    platform: Mapped[Platform] = mapped_column(Enum(Platform), index=True)
    handle: Mapped[str] = mapped_column(String(120), index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    group_name: Mapped[str] = mapped_column(String(80), default="默认分组")
    project_name: Mapped[str] = mapped_column(String(120), default="品牌矩阵")
    owner_name: Mapped[str] = mapped_column(String(80), default="未分配")
    executor_id: Mapped[str | None] = mapped_column(
        ForeignKey("executor_nodes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    health_status: Mapped[HealthStatus] = mapped_column(Enum(HealthStatus), default=HealthStatus.healthy)
    login_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    snapshots: Mapped[list[AccountMetricSnapshot]] = relationship(back_populates="account", cascade="all, delete-orphan")
    videos: Mapped[list[Video]] = relationship(back_populates="account", cascade="all, delete-orphan")
    interactions: Mapped[list[InteractionMessage]] = relationship(back_populates="account", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("platform", "handle", name="uq_platform_handle"),)


class InteractionMessage(Base):
    __tablename__ = "interaction_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True)
    platform_message_id: Mapped[str] = mapped_column(String(200))
    interaction_type: Mapped[InteractionType] = mapped_column(Enum(InteractionType), index=True)
    sender_name: Mapped[str] = mapped_column(String(160), default="未知用户")
    sender_avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content: Mapped[str] = mapped_column(Text, default="")
    subject_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    platform_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    account: Mapped[PlatformAccount] = relationship(back_populates="interactions")
    __table_args__ = (
        UniqueConstraint("account_id", "platform_message_id", name="uq_account_platform_message"),
    )


class InteractionPollingState(Base):
    __tablename__ = "interaction_polling_states"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    next_check_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class InteractionBaseline(Base):
    __tablename__ = "interaction_baselines"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    baseline_kind: Mapped[str] = mapped_column(String(40), primary_key=True)
    established_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class InteractionSeenItem(Base):
    __tablename__ = "interaction_seen_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    platform_message_id: Mapped[str] = mapped_column(String(200))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    __table_args__ = (
        UniqueConstraint("account_id", "platform_message_id", name="uq_seen_account_message"),
    )


class InteractionConversationCursor(Base):
    __tablename__ = "interaction_conversation_cursors"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    latest_marker: Mapped[str] = mapped_column(String(200))
    latest_message_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class AccountArchive(Base):
    __tablename__ = "account_archives"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    archived_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    archived_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class TalentProfile(Base):
    __tablename__ = "talent_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    owner_name: Mapped[str] = mapped_column(String(80), default="未分配")
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class PhoneAsset(Base):
    __tablename__ = "phone_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    label: Mapped[str] = mapped_column(String(120), default="")
    number_encrypted: Mapped[str] = mapped_column(Text)
    number_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    last_four: Mapped[str] = mapped_column(String(4), index=True)
    carrier: Mapped[str] = mapped_column(String(80), default="")
    plan_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class IdentityAsset(Base):
    __tablename__ = "identity_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    label: Mapped[str] = mapped_column(String(120), default="")
    subject_type: Mapped[str] = mapped_column(String(30), default="personal", index=True)
    name_encrypted: Mapped[str] = mapped_column(Text)
    name_mask: Mapped[str] = mapped_column(String(40))
    document_type: Mapped[str] = mapped_column(String(40), default="prc_id")
    document_number_encrypted: Mapped[str] = mapped_column(Text)
    document_number_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    document_last_four: Mapped[str] = mapped_column(String(4), index=True)
    company_name: Mapped[str] = mapped_column(String(200), default="")
    legal_representative_encrypted: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class MobileDevice(Base):
    __tablename__ = "mobile_devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    asset_code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    brand: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    os_name: Mapped[str] = mapped_column(String(60), default="")
    os_version: Mapped[str] = mapped_column(String(60), default="")
    serial_encrypted: Mapped[str] = mapped_column(Text, default="")
    serial_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    serial_last_four: Mapped[str] = mapped_column(String(4), default="")
    imei_encrypted: Mapped[str] = mapped_column(Text, default="")
    imei_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    imei_last_four: Mapped[str] = mapped_column(String(4), default="")
    custodian: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class TalentAccountBinding(Base):
    __tablename__ = "talent_account_bindings"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    talent_id: Mapped[str] = mapped_column(
        ForeignKey("talent_profiles.id", ondelete="CASCADE"), index=True
    )
    confirmed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class TalentDeviceBinding(Base):
    """Current IP-to-device assignment.

    talent_id is the primary key so one IP can only have one current device.
    device_id is intentionally non-unique because one device may host multiple IPs.
    Historical changes remain available through account binding history and audit logs.
    """

    __tablename__ = "talent_device_bindings"

    talent_id: Mapped[str] = mapped_column(
        ForeignKey("talent_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    device_id: Mapped[str] = mapped_column(
        ForeignKey("mobile_devices.id", ondelete="CASCADE"), index=True
    )
    assigned_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class TalentAccountSuggestion(Base):
    __tablename__ = "talent_account_suggestions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    talent_id: Mapped[str] = mapped_column(
        ForeignKey("talent_profiles.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[int] = mapped_column(Integer)
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    __table_args__ = (UniqueConstraint("account_id", "talent_id", name="uq_suggestion_account_talent"),)


class AccountPhoneBinding(Base):
    __tablename__ = "account_phone_bindings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    phone_id: Mapped[str] = mapped_column(ForeignKey("phone_assets.id", ondelete="CASCADE"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    bound_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    unbound_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class AccountIdentityBinding(Base):
    __tablename__ = "account_identity_bindings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    identity_id: Mapped[str] = mapped_column(
        ForeignKey("identity_assets.id", ondelete="CASCADE"), index=True
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    bound_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    unbound_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class AccountDeviceBinding(Base):
    __tablename__ = "account_device_bindings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[str] = mapped_column(ForeignKey("mobile_devices.id", ondelete="CASCADE"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    first_login_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    unbound_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (UniqueConstraint("account_id", "device_id", name="uq_account_device"),)


class WebLoginObservation(Base):
    __tablename__ = "web_login_observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True
    )
    command_id: Mapped[str | None] = mapped_column(
        ForeignKey("executor_commands.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    observed_display_name: Mapped[str] = mapped_column(String(160), default="")
    observed_handle: Mapped[str] = mapped_column(String(160), default="")
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_url: Mapped[str] = mapped_column(String(500), default="")
    auto_status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    review_status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class MatrixImportBatch(Base):
    __tablename__ = "matrix_import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    payload_encrypted: Mapped[str] = mapped_column(Text)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="validated", index=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AccountMetricSnapshot(Base):
    __tablename__ = "account_metric_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    followers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    plays: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    account: Mapped[PlatformAccount] = relationship(back_populates="snapshots")
    __table_args__ = (UniqueConstraint("account_id", "snapshot_date", name="uq_account_snapshot_day"),)


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    account_id: Mapped[str] = mapped_column(ForeignKey("platform_accounts.id", ondelete="CASCADE"), index=True)
    platform_video_id: Mapped[str] = mapped_column(String(160), index=True)
    title: Mapped[str] = mapped_column(String(300))
    cover_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    platform_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    plays: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    account: Mapped[PlatformAccount] = relationship(back_populates="videos")
    snapshots: Mapped[list[VideoMetricSnapshot]] = relationship(back_populates="video", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("account_id", "platform_video_id", name="uq_account_platform_video"),)


class VideoMetricSnapshot(Base):
    __tablename__ = "video_metric_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    plays: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    video: Mapped[Video] = relationship(back_populates="snapshots")
    __table_args__ = (UniqueConstraint("video_id", "snapshot_date", name="uq_video_snapshot_day"),)


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    video_path: Mapped[str] = mapped_column(String(500))
    cover_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_size: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PublishTask(Base):
    __tablename__ = "publish_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    name: Mapped[str] = mapped_column(String(200))
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.pending, index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    platform_overrides: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    asset: Mapped[Asset] = relationship()
    jobs: Mapped[list[PublishJob]] = relationship(back_populates="task", cascade="all, delete-orphan")


class PublishJob(Base):
    __tablename__ = "publish_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    task_id: Mapped[str] = mapped_column(ForeignKey("publish_tasks.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("platform_accounts.id"), index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.pending, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    platform_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_human_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    task: Mapped[PublishTask] = relationship(back_populates="jobs")
    account: Mapped[PlatformAccount] = relationship()


class ExecutorNode(Base):
    __tablename__ = "executor_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    token_hash: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    hostname: Mapped[str] = mapped_column(String(160), default="")
    version: Mapped[str] = mapped_column(String(40), default="0.1.0")
    status: Mapped[str] = mapped_column(String(30), default="offline")
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ExecutorPairingCode(Base):
    __tablename__ = "executor_pairing_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    executor_name: Mapped[str] = mapped_column(String(120))
    code_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ExecutorCommand(Base):
    __tablename__ = "executor_commands"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    executor_id: Mapped[str | None] = mapped_column(ForeignKey("executor_nodes.id"), nullable=True, index=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("platform_accounts.id"), nullable=True, index=True)
    publish_job_id: Mapped[str | None] = mapped_column(ForeignKey("publish_jobs.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_human_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CollectionSchedule(Base):
    __tablename__ = "collection_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    timezone: Mapped[str] = mapped_column(String(80), default="Asia/Shanghai")
    times: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["06:00"])
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource_type: Mapped[str] = mapped_column(String(80))
    resource_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
