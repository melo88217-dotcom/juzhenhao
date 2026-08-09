from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import Platform


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TalentCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    avatar_url: str | None = Field(default=None, max_length=500)
    owner_name: str = Field(default="未分配", max_length=80)
    note: str = Field(default="", max_length=3000)


class TalentUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    aliases: list[str] | None = Field(default=None, max_length=20)
    avatar_url: str | None = Field(default=None, max_length=500)
    owner_name: str | None = Field(default=None, max_length=80)
    status: Literal["active", "archived"] | None = None
    note: str | None = Field(default=None, max_length=3000)


class TalentOut(ORMModel):
    id: str
    code: str
    name: str
    aliases: list[str]
    avatar_url: str | None
    owner_name: str
    status: str
    note: str
    created_at: datetime
    updated_at: datetime


class PhoneCreate(BaseModel):
    label: str = Field(default="", max_length=120)
    number: str = Field(min_length=7, max_length=30)
    carrier: str = Field(default="", max_length=80)
    plan_name: str = Field(default="", max_length=120)
    status: Literal["active", "expiring", "suspended", "archived"] = "active"
    expires_at: date | None = None
    note: str = Field(default="", max_length=3000)

    @field_validator("number")
    @classmethod
    def validate_number(cls, value: str) -> str:
        digits = "".join(character for character in value if character.isdigit())
        if not 7 <= len(digits) <= 20:
            raise ValueError("手机号应包含 7 到 20 位数字")
        return value.strip()


class PhoneUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    number: str | None = Field(default=None, min_length=7, max_length=30)
    carrier: str | None = Field(default=None, max_length=80)
    plan_name: str | None = Field(default=None, max_length=120)
    status: Literal["active", "expiring", "suspended", "archived"] | None = None
    expires_at: date | None = None
    note: str | None = Field(default=None, max_length=3000)


class PhoneOut(ORMModel):
    id: str
    label: str
    masked_number: str
    last_four: str
    carrier: str
    plan_name: str
    status: str
    expires_at: date | None
    note: str
    archived_at: datetime | None
    account_count: int = 0
    created_at: datetime
    updated_at: datetime


class IdentityCreate(BaseModel):
    label: str = Field(default="", max_length=120)
    subject_type: Literal["personal", "company"] = "personal"
    name: str = Field(min_length=1, max_length=120)
    document_type: Literal["prc_id", "passport", "business_license", "other"] = "prc_id"
    document_number: str = Field(min_length=4, max_length=80)
    company_name: str = Field(default="", max_length=200)
    legal_representative: str = Field(default="", max_length=120)
    status: Literal["active", "archived"] = "active"
    note: str = Field(default="", max_length=3000)


class IdentityUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    subject_type: Literal["personal", "company"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    document_type: Literal["prc_id", "passport", "business_license", "other"] | None = None
    document_number: str | None = Field(default=None, min_length=4, max_length=80)
    company_name: str | None = Field(default=None, max_length=200)
    legal_representative: str | None = Field(default=None, max_length=120)
    status: Literal["active", "archived"] | None = None
    note: str | None = Field(default=None, max_length=3000)


class IdentityOut(ORMModel):
    id: str
    label: str
    subject_type: str
    masked_name: str
    document_type: str
    masked_document_number: str
    document_last_four: str
    company_name: str
    status: str
    note: str
    archived_at: datetime | None
    account_count: int = 0
    created_at: datetime
    updated_at: datetime


class DeviceCreate(BaseModel):
    asset_code: str = Field(min_length=1, max_length=50)
    brand: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=120)
    os_name: str = Field(default="", max_length=60)
    os_version: str = Field(default="", max_length=60)
    serial_number: str = Field(default="", max_length=160)
    imei: str = Field(default="", max_length=40)
    custodian: str = Field(default="", max_length=80)
    status: Literal["active", "repair", "retired", "archived"] = "active"
    note: str = Field(default="", max_length=3000)


class DeviceUpdate(BaseModel):
    asset_code: str | None = Field(default=None, min_length=1, max_length=50)
    brand: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=120)
    os_name: str | None = Field(default=None, max_length=60)
    os_version: str | None = Field(default=None, max_length=60)
    serial_number: str | None = Field(default=None, max_length=160)
    imei: str | None = Field(default=None, max_length=40)
    custodian: str | None = Field(default=None, max_length=80)
    status: Literal["active", "repair", "retired", "archived"] | None = None
    note: str | None = Field(default=None, max_length=3000)


class DeviceOut(ORMModel):
    id: str
    asset_code: str
    brand: str
    model: str
    os_name: str
    os_version: str
    masked_serial: str
    masked_imei: str
    custodian: str
    status: str
    note: str
    archived_at: datetime | None
    active_account_count: int = 0
    active_talent_count: int = 0
    created_at: datetime
    updated_at: datetime


class BindAssetIn(BaseModel):
    asset_id: str


class CompleteAccountAssetsIn(BaseModel):
    phone_id: str | None = None
    identity_id: str | None = None
    # Kept for compatibility with older clients. New UI manages a single
    # current device through the talent/IP endpoint.
    device_ids: list[str] = Field(default_factory=list, max_length=1)


class AssignTalentDeviceIn(BaseModel):
    device_id: str | None = None


class ConfirmSuggestionIn(BaseModel):
    talent_id: str | None = None


class ReviewLoginIn(BaseModel):
    decision: Literal["confirmed_match", "confirmed_mismatch"]


class AccountMatrixItem(BaseModel):
    id: str
    platform: Platform
    display_name: str
    handle: str
    login_valid: bool
    executor_name: str = ""
    executor_status: Literal["online", "offline", "unbound"] = "unbound"
    phone: PhoneOut | None = None
    identity: IdentityOut | None = None
    devices: list[DeviceOut] = Field(default_factory=list)
    login_status: str = "unavailable"
    observed_display_name: str = ""
    observed_handle: str = ""
    observed_at: datetime | None = None


class TalentMatrixItem(TalentOut):
    accounts: list[AccountMatrixItem] = Field(default_factory=list)
    platform_count: int = 0
    platform_coverage_complete: bool = False
    login_status: str = "unavailable"
    phone_count: int = 0
    identity_count: int = 0
    device: DeviceOut | None = None
    device_count: int = 0


class RiskItem(BaseModel):
    id: str
    type: str
    tone: Literal["danger", "warning", "info"]
    title: str
    detail: str
    talent_id: str | None = None
    account_id: str | None = None


class MatrixStats(BaseModel):
    talents: int
    accounts: int
    coverage_rate: int
    login_pending: int
    active_phones: int
    active_devices: int


class MatrixOverview(BaseModel):
    stats: MatrixStats
    talents: list[TalentMatrixItem]
    unassigned_accounts: list[AccountMatrixItem]
    risks: list[RiskItem]
    pending_suggestions: int


class SuggestionOut(BaseModel):
    id: str
    account_id: str
    account_name: str
    platform: Platform
    talent_id: str
    talent_name: str
    score: int
    reasons: list[str]
    status: str
    created_at: datetime


class LoginObservationOut(ORMModel):
    id: str
    account_id: str
    command_id: str | None
    observed_display_name: str
    observed_handle: str
    avatar_url: str | None
    page_url: str
    auto_status: str
    review_status: str
    detected_at: datetime


class BindingHistoryItem(BaseModel):
    id: str
    kind: Literal["phone", "identity", "device"]
    asset_id: str
    asset_label: str
    active: bool
    bound_at: datetime
    unbound_at: datetime | None
    last_seen_at: datetime | None = None


class AccountBindingHistory(BaseModel):
    account_id: str
    items: list[BindingHistoryItem]


class RevealOut(BaseModel):
    resource_type: str
    resource_id: str
    fields: dict[str, str]


class ImportValidation(BaseModel):
    token: str | None = None
    valid_rows: int
    errors: list[dict[str, Any]]
    sheets: dict[str, int]
