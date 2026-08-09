from __future__ import annotations

import json
from copy import copy
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..matrix_schemas import (
    AssignTalentDeviceIn,
    BindAssetIn,
    AccountBindingHistory,
    BindingHistoryItem,
    CompleteAccountAssetsIn,
    ConfirmSuggestionIn,
    DeviceCreate,
    DeviceOut,
    DeviceUpdate,
    IdentityCreate,
    IdentityOut,
    IdentityUpdate,
    ImportValidation,
    LoginObservationOut,
    MatrixOverview,
    PhoneCreate,
    PhoneOut,
    PhoneUpdate,
    RevealOut,
    ReviewLoginIn,
    SuggestionOut,
    TalentCreate,
    TalentOut,
    TalentUpdate,
)
from ..models import (
    AccountDeviceBinding,
    AccountIdentityBinding,
    AccountPhoneBinding,
    ExecutorCommand,
    ExecutorNode,
    IdentityAsset,
    MatrixImportBatch,
    MobileDevice,
    PhoneAsset,
    Platform,
    PlatformAccount,
    Role,
    TalentAccountBinding,
    TalentAccountSuggestion,
    TalentDeviceBinding,
    TalentProfile,
    User,
    WebLoginObservation,
    utc_now,
)
from ..services.executor_status import is_executor_online
from ..services.matrix_assets import (
    assign_talent_device,
    bind_account_to_talent,
    build_overview,
    device_out,
    identity_out,
    phone_out,
    refresh_suggestions,
    suggestion_out,
)
from ..services.sensitive_data import (
    decrypt_value,
    encrypt_value,
    fingerprint_value,
    last_digits,
)


router = APIRouter(prefix="/matrix-assets", tags=["matrix-assets"])
EDITOR_ROLES = (Role.super_admin, Role.manager)
OPERATING_ROLES = (Role.super_admin, Role.manager, Role.operator)


def _not_found(label: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{label}不存在")


def _commit_or_conflict(db: Session, detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=detail) from exc


def _flush_or_conflict(db: Session, detail: str) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=detail) from exc


def _active_phone_binding(db: Session, account_id: str) -> AccountPhoneBinding | None:
    return db.scalar(select(AccountPhoneBinding).where(
        AccountPhoneBinding.account_id == account_id,
        AccountPhoneBinding.active.is_(True),
    ))


def _active_identity_binding(db: Session, account_id: str) -> AccountIdentityBinding | None:
    return db.scalar(select(AccountIdentityBinding).where(
        AccountIdentityBinding.account_id == account_id,
        AccountIdentityBinding.active.is_(True),
    ))


def _ensure_account(db: Session, account_id: str) -> PlatformAccount:
    account = db.get(PlatformAccount, account_id)
    if not account:
        raise _not_found("平台账号")
    return account


@router.get("/overview", response_model=MatrixOverview)
def overview(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    keyword: str | None = Query(default=None, max_length=80),
    platform: str | None = Query(default=None, max_length=40),
    login_status: str | None = Query(default=None, max_length=30),
) -> MatrixOverview:
    return build_overview(db, keyword=keyword, platform=platform, login_status=login_status)


@router.get("/talents", response_model=list[TalentOut])
def list_talents(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    archived: bool = False,
) -> list[TalentProfile]:
    status = "archived" if archived else "active"
    return list(db.scalars(select(TalentProfile).where(TalentProfile.status == status).order_by(TalentProfile.code)))


@router.post("/talents", response_model=TalentOut, status_code=201)
def create_talent(
    payload: TalentCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> TalentProfile:
    talent = TalentProfile(**payload.model_dump())
    db.add(talent)
    _flush_or_conflict(db, "达人编号已经存在")
    write_audit(db, user=user, action="matrix.talent.create", resource_type="talent", resource_id=talent.id, request=request)
    _commit_or_conflict(db, "达人编号已经存在")
    db.refresh(talent)
    return talent


@router.patch("/talents/{talent_id}", response_model=TalentOut)
def update_talent(
    talent_id: str,
    payload: TalentUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> TalentProfile:
    talent = db.get(TalentProfile, talent_id)
    if not talent:
        raise _not_found("达人")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(talent, field, value)
    write_audit(db, user=user, action="matrix.talent.update", resource_type="talent", resource_id=talent.id, detail={"fields": sorted(changes)}, request=request)
    _commit_or_conflict(db, "达人编号已经存在")
    db.refresh(talent)
    return talent


@router.post("/talents/{talent_id}/archive", response_model=TalentOut)
def archive_talent(
    talent_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> TalentProfile:
    talent = db.get(TalentProfile, talent_id)
    if not talent:
        raise _not_found("达人")
    assign_talent_device(db, talent_id=talent.id, device_id=None, user=user)
    talent.status = "archived"
    write_audit(db, user=user, action="matrix.talent.archive", resource_type="talent", resource_id=talent.id, request=request)
    db.commit()
    db.refresh(talent)
    return talent


@router.put("/talents/{talent_id}/device", status_code=204)
def assign_current_talent_device(
    talent_id: str,
    payload: AssignTalentDeviceIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    talent = db.get(TalentProfile, talent_id)
    if not talent or talent.status != "active":
        raise _not_found("达人")
    device = db.get(MobileDevice, payload.device_id) if payload.device_id else None
    if payload.device_id and (not device or device.archived_at):
        raise _not_found("移动设备")
    previous_device_id = assign_talent_device(
        db,
        talent_id=talent.id,
        device_id=device.id if device else None,
        user=user,
    )
    previous_device = db.get(MobileDevice, previous_device_id) if previous_device_id else None
    write_audit(
        db,
        user=user,
        action="matrix.talent.device.assign",
        resource_type="talent",
        resource_id=talent.id,
        detail={
            "previous_device_asset_code": previous_device.asset_code if previous_device else None,
            "device_asset_code": device.asset_code if device else None,
        },
        request=request,
    )
    db.commit()


@router.get("/phones", response_model=list[PhoneOut])
def list_phones(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    archived: bool = False,
) -> list[PhoneOut]:
    items = list(db.scalars(select(PhoneAsset).order_by(PhoneAsset.created_at.desc())))
    return [phone_out(db, item) for item in items if bool(item.archived_at) == archived]


@router.post("/phones", response_model=PhoneOut, status_code=201)
def create_phone(
    payload: PhoneCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> PhoneOut:
    phone = PhoneAsset(
        label=payload.label,
        number_encrypted=encrypt_value(payload.number),
        number_hash=fingerprint_value(payload.number),
        last_four=last_digits(payload.number),
        carrier=payload.carrier,
        plan_name=payload.plan_name,
        status=payload.status,
        expires_at=payload.expires_at,
        note=payload.note,
    )
    db.add(phone)
    _flush_or_conflict(db, "该手机号已经存在")
    write_audit(db, user=user, action="matrix.phone.create", resource_type="phone", resource_id=phone.id, detail={"last_four": phone.last_four}, request=request)
    _commit_or_conflict(db, "该手机号已经存在")
    db.refresh(phone)
    return phone_out(db, phone)


@router.patch("/phones/{phone_id}", response_model=PhoneOut)
def update_phone(
    phone_id: str,
    payload: PhoneUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> PhoneOut:
    phone = db.get(PhoneAsset, phone_id)
    if not phone:
        raise _not_found("手机号")
    changes = payload.model_dump(exclude_unset=True)
    number = changes.pop("number", None)
    if number:
        phone.number_encrypted = encrypt_value(number)
        phone.number_hash = fingerprint_value(number)
        phone.last_four = last_digits(number)
    for field, value in changes.items():
        setattr(phone, field, value)
    write_audit(db, user=user, action="matrix.phone.update", resource_type="phone", resource_id=phone.id, detail={"fields": sorted([*changes, *( ["number"] if number else [])])}, request=request)
    _commit_or_conflict(db, "该手机号已经存在")
    db.refresh(phone)
    return phone_out(db, phone)


@router.post("/phones/{phone_id}/archive", response_model=PhoneOut)
def archive_phone(
    phone_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> PhoneOut:
    phone = db.get(PhoneAsset, phone_id)
    if not phone:
        raise _not_found("手机号")
    phone.status = "archived"
    phone.archived_at = utc_now()
    for binding in db.scalars(select(AccountPhoneBinding).where(AccountPhoneBinding.phone_id == phone.id, AccountPhoneBinding.active.is_(True))):
        binding.active = False
        binding.unbound_at = utc_now()
    write_audit(db, user=user, action="matrix.phone.archive", resource_type="phone", resource_id=phone.id, detail={"last_four": phone.last_four}, request=request)
    db.commit()
    db.refresh(phone)
    return phone_out(db, phone)


@router.get("/identities", response_model=list[IdentityOut])
def list_identities(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    archived: bool = False,
) -> list[IdentityOut]:
    items = list(db.scalars(select(IdentityAsset).order_by(IdentityAsset.created_at.desc())))
    return [identity_out(db, item) for item in items if bool(item.archived_at) == archived]


@router.post("/identities", response_model=IdentityOut, status_code=201)
def create_identity(
    payload: IdentityCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> IdentityOut:
    identity = IdentityAsset(
        label=payload.label,
        subject_type=payload.subject_type,
        name_encrypted=encrypt_value(payload.name),
        name_mask="",
        document_type=payload.document_type,
        document_number_encrypted=encrypt_value(payload.document_number),
        document_number_hash=fingerprint_value(payload.document_number),
        document_last_four=last_digits(payload.document_number),
        company_name=payload.company_name,
        legal_representative_encrypted=encrypt_value(payload.legal_representative),
        status=payload.status,
        note=payload.note,
    )
    db.add(identity)
    _flush_or_conflict(db, "该实名证件已经存在")
    write_audit(db, user=user, action="matrix.identity.create", resource_type="identity", resource_id=identity.id, detail={"document_last_four": identity.document_last_four}, request=request)
    _commit_or_conflict(db, "该实名证件已经存在")
    db.refresh(identity)
    return identity_out(db, identity)


@router.patch("/identities/{identity_id}", response_model=IdentityOut)
def update_identity(
    identity_id: str,
    payload: IdentityUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> IdentityOut:
    identity = db.get(IdentityAsset, identity_id)
    if not identity:
        raise _not_found("实名主体")
    changes = payload.model_dump(exclude_unset=True)
    name = changes.pop("name", None)
    document = changes.pop("document_number", None)
    representative = changes.pop("legal_representative", None)
    if name is not None:
        identity.name_encrypted = encrypt_value(name)
    if document is not None:
        identity.document_number_encrypted = encrypt_value(document)
        identity.document_number_hash = fingerprint_value(document)
        identity.document_last_four = last_digits(document)
    if representative is not None:
        identity.legal_representative_encrypted = encrypt_value(representative)
    for field, value in changes.items():
        setattr(identity, field, value)
    sensitive_fields = [field for field, value in (("name", name), ("document_number", document), ("legal_representative", representative)) if value is not None]
    write_audit(db, user=user, action="matrix.identity.update", resource_type="identity", resource_id=identity.id, detail={"fields": sorted([*changes, *sensitive_fields])}, request=request)
    _commit_or_conflict(db, "该实名证件已经存在")
    db.refresh(identity)
    return identity_out(db, identity)


@router.post("/identities/{identity_id}/archive", response_model=IdentityOut)
def archive_identity(
    identity_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> IdentityOut:
    identity = db.get(IdentityAsset, identity_id)
    if not identity:
        raise _not_found("实名主体")
    identity.status = "archived"
    identity.archived_at = utc_now()
    for binding in db.scalars(select(AccountIdentityBinding).where(AccountIdentityBinding.identity_id == identity.id, AccountIdentityBinding.active.is_(True))):
        binding.active = False
        binding.unbound_at = utc_now()
    write_audit(db, user=user, action="matrix.identity.archive", resource_type="identity", resource_id=identity.id, detail={"document_last_four": identity.document_last_four}, request=request)
    db.commit()
    db.refresh(identity)
    return identity_out(db, identity)


@router.get("/devices", response_model=list[DeviceOut])
def list_devices(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    archived: bool = False,
) -> list[DeviceOut]:
    items = list(db.scalars(select(MobileDevice).order_by(MobileDevice.created_at.desc())))
    return [device_out(db, item) for item in items if bool(item.archived_at) == archived]


@router.post("/devices", response_model=DeviceOut, status_code=201)
def create_device(
    payload: DeviceCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> DeviceOut:
    device = MobileDevice(
        asset_code=payload.asset_code,
        brand=payload.brand,
        model=payload.model,
        os_name=payload.os_name,
        os_version=payload.os_version,
        serial_encrypted=encrypt_value(payload.serial_number),
        serial_hash=fingerprint_value(payload.serial_number) if payload.serial_number else None,
        serial_last_four=last_digits(payload.serial_number),
        imei_encrypted=encrypt_value(payload.imei),
        imei_hash=fingerprint_value(payload.imei) if payload.imei else None,
        imei_last_four=last_digits(payload.imei),
        custodian=payload.custodian,
        status=payload.status,
        note=payload.note,
    )
    db.add(device)
    _flush_or_conflict(db, "设备资产编号、序列号或 IMEI 已存在")
    write_audit(db, user=user, action="matrix.device.create", resource_type="device", resource_id=device.id, detail={"asset_code": device.asset_code}, request=request)
    _commit_or_conflict(db, "设备资产编号、序列号或 IMEI 已存在")
    db.refresh(device)
    return device_out(db, device)


@router.patch("/devices/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: str,
    payload: DeviceUpdate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> DeviceOut:
    device = db.get(MobileDevice, device_id)
    if not device:
        raise _not_found("移动设备")
    changes = payload.model_dump(exclude_unset=True)
    serial = changes.pop("serial_number", None)
    imei = changes.pop("imei", None)
    if serial is not None:
        device.serial_encrypted = encrypt_value(serial)
        device.serial_hash = fingerprint_value(serial) if serial else None
        device.serial_last_four = last_digits(serial)
    if imei is not None:
        device.imei_encrypted = encrypt_value(imei)
        device.imei_hash = fingerprint_value(imei) if imei else None
        device.imei_last_four = last_digits(imei)
    for field, value in changes.items():
        setattr(device, field, value)
    sensitive_fields = [field for field, value in (("serial_number", serial), ("imei", imei)) if value is not None]
    write_audit(db, user=user, action="matrix.device.update", resource_type="device", resource_id=device.id, detail={"fields": sorted([*changes, *sensitive_fields])}, request=request)
    _commit_or_conflict(db, "设备资产编号、序列号或 IMEI 已存在")
    db.refresh(device)
    return device_out(db, device)


@router.post("/devices/{device_id}/archive", response_model=DeviceOut)
def archive_device(
    device_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> DeviceOut:
    device = db.get(MobileDevice, device_id)
    if not device:
        raise _not_found("移动设备")
    device.status = "archived"
    device.archived_at = utc_now()
    talent_ids = list(db.scalars(
        select(TalentDeviceBinding.talent_id).where(
            TalentDeviceBinding.device_id == device.id
        )
    ))
    for talent_id in talent_ids:
        assign_talent_device(db, talent_id=talent_id, device_id=None, user=user)
    for binding in db.scalars(select(AccountDeviceBinding).where(AccountDeviceBinding.device_id == device.id, AccountDeviceBinding.active.is_(True))):
        binding.active = False
        binding.unbound_at = utc_now()
    write_audit(db, user=user, action="matrix.device.archive", resource_type="device", resource_id=device.id, detail={"asset_code": device.asset_code}, request=request)
    db.commit()
    db.refresh(device)
    return device_out(db, device)


@router.post("/reveal/{resource_type}/{resource_id}", response_model=RevealOut)
def reveal_sensitive(
    resource_type: str,
    resource_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> RevealOut:
    fields: dict[str, str]
    if resource_type == "phone":
        item = db.get(PhoneAsset, resource_id)
        if not item:
            raise _not_found("手机号")
        fields = {"number": decrypt_value(item.number_encrypted)}
    elif resource_type == "identity":
        item = db.get(IdentityAsset, resource_id)
        if not item:
            raise _not_found("实名主体")
        fields = {
            "name": decrypt_value(item.name_encrypted),
            "document_number": decrypt_value(item.document_number_encrypted),
            "legal_representative": decrypt_value(item.legal_representative_encrypted),
        }
    elif resource_type == "device":
        item = db.get(MobileDevice, resource_id)
        if not item:
            raise _not_found("移动设备")
        fields = {
            "serial_number": decrypt_value(item.serial_encrypted),
            "imei": decrypt_value(item.imei_encrypted),
        }
    else:
        raise HTTPException(status_code=400, detail="不支持的敏感资源类型")
    write_audit(db, user=user, action="matrix.sensitive.reveal", resource_type=resource_type, resource_id=resource_id, detail={"fields": sorted(fields)}, request=request)
    db.commit()
    return RevealOut(resource_type=resource_type, resource_id=resource_id, fields=fields)


@router.post("/accounts/{account_id}/talent/{talent_id}", status_code=204)
def bind_talent(
    account_id: str,
    talent_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    _ensure_account(db, account_id)
    if not db.get(TalentProfile, talent_id):
        raise _not_found("达人")
    bind_account_to_talent(db, account_id=account_id, talent_id=talent_id, user=user)
    write_audit(db, user=user, action="matrix.account.talent.bind", resource_type="account", resource_id=account_id, detail={"talent_id": talent_id}, request=request)
    db.commit()


@router.delete("/accounts/{account_id}/talent", status_code=204)
def unbind_talent(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    binding = db.get(TalentAccountBinding, account_id)
    if binding:
        now = utc_now()
        for device_binding in db.scalars(select(AccountDeviceBinding).where(
            AccountDeviceBinding.account_id == account_id,
            AccountDeviceBinding.active.is_(True),
        )):
            device_binding.active = False
            device_binding.unbound_at = now
            device_binding.changed_by = user.id
        db.delete(binding)
        write_audit(db, user=user, action="matrix.account.talent.unbind", resource_type="account", resource_id=account_id, request=request)
        db.commit()


@router.put("/accounts/{account_id}/assets", status_code=204)
def complete_account_assets(
    account_id: str,
    payload: CompleteAccountAssetsIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    """Replace phone/identity bindings atomically; no executor is required.

    device_ids is accepted only for compatibility and is promoted to the
    account's IP-level current device.
    """
    _ensure_account(db, account_id)

    phone = db.get(PhoneAsset, payload.phone_id) if payload.phone_id else None
    if payload.phone_id and (not phone or phone.archived_at):
        raise _not_found("手机号")
    identity = db.get(IdentityAsset, payload.identity_id) if payload.identity_id else None
    if payload.identity_id and (not identity or identity.archived_at):
        raise _not_found("实名主体")

    target_device = db.get(MobileDevice, payload.device_ids[0]) if payload.device_ids else None
    if payload.device_ids and (not target_device or target_device.archived_at):
        raise _not_found("移动设备")

    now = utc_now()
    current_phone = _active_phone_binding(db, account_id)
    if current_phone and current_phone.phone_id != payload.phone_id:
        current_phone.active = False
        current_phone.unbound_at = now
        current_phone.changed_by = user.id
    if payload.phone_id and (not current_phone or current_phone.phone_id != payload.phone_id):
        db.add(AccountPhoneBinding(account_id=account_id, phone_id=payload.phone_id, changed_by=user.id))

    current_identity = _active_identity_binding(db, account_id)
    if current_identity and current_identity.identity_id != payload.identity_id:
        current_identity.active = False
        current_identity.unbound_at = now
        current_identity.changed_by = user.id
    if payload.identity_id and (not current_identity or current_identity.identity_id != payload.identity_id):
        db.add(AccountIdentityBinding(account_id=account_id, identity_id=payload.identity_id, changed_by=user.id))

    if target_device:
        talent_binding = db.get(TalentAccountBinding, account_id)
        if not talent_binding:
            raise HTTPException(status_code=409, detail="账号尚未归属IP，请先确认账号归属后再设置登录设备")
        assign_talent_device(
            db,
            talent_id=talent_binding.talent_id,
            device_id=target_device.id,
            user=user,
        )

    write_audit(
        db,
        user=user,
        action="matrix.account.assets.save",
        resource_type="account",
        resource_id=account_id,
        detail={
            "phone_last_four": phone.last_four if phone else None,
            "identity_document_last_four": identity.document_last_four if identity else None,
            "device_asset_code": target_device.asset_code if target_device else None,
        },
        request=request,
    )
    db.commit()


@router.post("/accounts/{account_id}/phone", status_code=204)
def bind_phone(
    account_id: str,
    payload: BindAssetIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    _ensure_account(db, account_id)
    phone = db.get(PhoneAsset, payload.asset_id)
    if not phone or phone.archived_at:
        raise _not_found("手机号")
    current = _active_phone_binding(db, account_id)
    if current:
        current.active = False
        current.unbound_at = utc_now()
    db.add(AccountPhoneBinding(account_id=account_id, phone_id=phone.id, changed_by=user.id))
    write_audit(db, user=user, action="matrix.account.phone.bind", resource_type="account", resource_id=account_id, detail={"phone_id": phone.id, "last_four": phone.last_four}, request=request)
    db.commit()


@router.delete("/accounts/{account_id}/phone", status_code=204)
def unbind_phone(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    binding = _active_phone_binding(db, account_id)
    if binding:
        binding.active = False
        binding.unbound_at = utc_now()
        binding.changed_by = user.id
        write_audit(db, user=user, action="matrix.account.phone.unbind", resource_type="account", resource_id=account_id, request=request)
        db.commit()


@router.post("/accounts/{account_id}/identity", status_code=204)
def bind_identity(
    account_id: str,
    payload: BindAssetIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    _ensure_account(db, account_id)
    identity = db.get(IdentityAsset, payload.asset_id)
    if not identity or identity.archived_at:
        raise _not_found("实名主体")
    current = _active_identity_binding(db, account_id)
    if current:
        current.active = False
        current.unbound_at = utc_now()
    db.add(AccountIdentityBinding(account_id=account_id, identity_id=identity.id, changed_by=user.id))
    write_audit(db, user=user, action="matrix.account.identity.bind", resource_type="account", resource_id=account_id, detail={"identity_id": identity.id, "document_last_four": identity.document_last_four}, request=request)
    db.commit()


@router.delete("/accounts/{account_id}/identity", status_code=204)
def unbind_identity(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    binding = _active_identity_binding(db, account_id)
    if binding:
        binding.active = False
        binding.unbound_at = utc_now()
        binding.changed_by = user.id
        write_audit(db, user=user, action="matrix.account.identity.unbind", resource_type="account", resource_id=account_id, request=request)
        db.commit()


@router.post("/accounts/{account_id}/devices", status_code=204)
def bind_device(
    account_id: str,
    payload: BindAssetIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    _ensure_account(db, account_id)
    device = db.get(MobileDevice, payload.asset_id)
    if not device or device.archived_at:
        raise _not_found("移动设备")
    talent_binding = db.get(TalentAccountBinding, account_id)
    if not talent_binding:
        raise HTTPException(status_code=409, detail="账号尚未归属IP，请先确认账号归属后再设置登录设备")
    previous_device_id = assign_talent_device(
        db,
        talent_id=talent_binding.talent_id,
        device_id=device.id,
        user=user,
    )
    write_audit(
        db,
        user=user,
        action="matrix.talent.device.assign",
        resource_type="talent",
        resource_id=talent_binding.talent_id,
        detail={
            "source": "legacy_account_endpoint",
            "account_id": account_id,
            "previous_device_id": previous_device_id,
            "device_id": device.id,
            "asset_code": device.asset_code,
        },
        request=request,
    )
    db.commit()


@router.delete("/accounts/{account_id}/devices/{device_id}", status_code=204)
def unbind_device(
    account_id: str,
    device_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    talent_binding = db.get(TalentAccountBinding, account_id)
    current = db.get(TalentDeviceBinding, talent_binding.talent_id) if talent_binding else None
    if current and current.device_id == device_id:
        assign_talent_device(
            db,
            talent_id=current.talent_id,
            device_id=None,
            user=user,
        )
        write_audit(
            db,
            user=user,
            action="matrix.talent.device.assign",
            resource_type="talent",
            resource_id=current.talent_id,
            detail={
                "source": "legacy_account_endpoint",
                "account_id": account_id,
                "previous_device_id": device_id,
                "device_id": None,
            },
            request=request,
        )
        db.commit()


@router.get("/suggestions", response_model=list[SuggestionOut])
def list_suggestions(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    status: str = "pending",
) -> list[SuggestionOut]:
    items = list(db.scalars(
        select(TalentAccountSuggestion)
        .where(TalentAccountSuggestion.status == status)
        .order_by(TalentAccountSuggestion.score.desc(), TalentAccountSuggestion.created_at.desc())
    ))
    return [suggestion_out(db, item) for item in items]


@router.post("/suggestions/refresh", response_model=list[SuggestionOut])
def generate_suggestions(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> list[SuggestionOut]:
    items = refresh_suggestions(db)
    write_audit(db, user=user, action="matrix.suggestion.refresh", resource_type="matrix_assets", detail={"count": len(items)}, request=request)
    db.commit()
    return [suggestion_out(db, item) for item in items]


@router.post("/suggestions/{suggestion_id}/confirm", status_code=204)
def confirm_suggestion(
    suggestion_id: str,
    payload: ConfirmSuggestionIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    suggestion = db.get(TalentAccountSuggestion, suggestion_id)
    if not suggestion:
        raise _not_found("匹配建议")
    talent_id = payload.talent_id or suggestion.talent_id
    if not db.get(TalentProfile, talent_id):
        raise _not_found("达人")
    bind_account_to_talent(db, account_id=suggestion.account_id, talent_id=talent_id, user=user)
    write_audit(db, user=user, action="matrix.suggestion.confirm", resource_type="suggestion", resource_id=suggestion.id, detail={"account_id": suggestion.account_id, "talent_id": talent_id}, request=request)
    db.commit()


@router.post("/suggestions/{suggestion_id}/reject", status_code=204)
def reject_suggestion(
    suggestion_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> None:
    suggestion = db.get(TalentAccountSuggestion, suggestion_id)
    if not suggestion:
        raise _not_found("匹配建议")
    suggestion.status = "rejected"
    suggestion.reviewed_by = user.id
    suggestion.reviewed_at = utc_now()
    write_audit(db, user=user, action="matrix.suggestion.reject", resource_type="suggestion", resource_id=suggestion.id, request=request)
    db.commit()


@router.post("/accounts/{account_id}/inspect-login", status_code=202)
def inspect_login(
    account_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*OPERATING_ROLES))],
) -> dict:
    account = _ensure_account(db, account_id)
    if not account.executor_id:
        raise HTTPException(status_code=409, detail="账号尚未绑定执行终端")
    executor = db.get(ExecutorNode, account.executor_id)
    if not is_executor_online(executor):
        raise HTTPException(status_code=409, detail="绑定的执行终端当前离线")
    command = db.scalar(select(ExecutorCommand).where(
        ExecutorCommand.account_id == account.id,
        ExecutorCommand.kind == "inspect_login_identity",
        ExecutorCommand.status.in_(("queued", "running")),
    ))
    if not command:
        command = ExecutorCommand(
            executor_id=account.executor_id,
            account_id=account.id,
            kind="inspect_login_identity",
            payload={"platform": account.platform.value, "account_id": account.id, "requested_at": utc_now().isoformat()},
        )
        db.add(command)
        db.flush()
    write_audit(db, user=user, action="matrix.login.inspect", resource_type="executor_command", resource_id=command.id, detail={"account_id": account.id}, request=request)
    db.commit()
    return {"command_id": command.id, "status": command.status}


@router.get("/accounts/{account_id}/binding-history", response_model=AccountBindingHistory)
def binding_history(
    account_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> AccountBindingHistory:
    _ensure_account(db, account_id)
    items: list[BindingHistoryItem] = []
    for binding in db.scalars(select(AccountPhoneBinding).where(AccountPhoneBinding.account_id == account_id)):
        phone = db.get(PhoneAsset, binding.phone_id)
        items.append(BindingHistoryItem(
            id=binding.id, kind="phone", asset_id=binding.phone_id,
            asset_label=phone_out(db, phone).masked_number if phone else "已删除手机号",
            active=binding.active, bound_at=binding.bound_at, unbound_at=binding.unbound_at,
        ))
    for binding in db.scalars(select(AccountIdentityBinding).where(AccountIdentityBinding.account_id == account_id)):
        identity = db.get(IdentityAsset, binding.identity_id)
        items.append(BindingHistoryItem(
            id=binding.id, kind="identity", asset_id=binding.identity_id,
            asset_label=identity_out(db, identity).masked_name if identity else "已删除实名主体",
            active=binding.active, bound_at=binding.bound_at, unbound_at=binding.unbound_at,
        ))
    for binding in db.scalars(select(AccountDeviceBinding).where(AccountDeviceBinding.account_id == account_id)):
        device = db.get(MobileDevice, binding.device_id)
        items.append(BindingHistoryItem(
            id=binding.id, kind="device", asset_id=binding.device_id,
            asset_label=device.asset_code if device else "已删除设备",
            active=binding.active, bound_at=binding.first_login_at, unbound_at=binding.unbound_at,
            last_seen_at=binding.last_seen_at,
        ))
    items.sort(key=lambda item: item.bound_at, reverse=True)
    return AccountBindingHistory(account_id=account_id, items=items)


@router.get("/accounts/{account_id}/login-observations", response_model=list[LoginObservationOut])
def list_login_observations(
    account_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[WebLoginObservation]:
    _ensure_account(db, account_id)
    return list(db.scalars(
        select(WebLoginObservation)
        .where(WebLoginObservation.account_id == account_id)
        .order_by(WebLoginObservation.detected_at.desc())
        .limit(50)
    ))


@router.post("/login-observations/{observation_id}/review", response_model=LoginObservationOut)
def review_login_observation(
    observation_id: str,
    payload: ReviewLoginIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> WebLoginObservation:
    observation = db.get(WebLoginObservation, observation_id)
    if not observation:
        raise _not_found("网页登录核验记录")
    observation.review_status = payload.decision
    observation.reviewed_by = user.id
    observation.reviewed_at = utc_now()
    write_audit(db, user=user, action="matrix.login.review", resource_type="web_login_observation", resource_id=observation.id, detail={"decision": payload.decision, "account_id": observation.account_id}, request=request)
    db.commit()
    db.refresh(observation)
    return observation


IMPORT_HEADERS = {
    "达人档案": ["达人编号", "达人名称", "别名", "负责人", "备注"],
    "手机号": ["标签", "手机号", "运营商", "套餐", "状态", "到期日", "备注"],
    "实名主体": ["标签", "主体类型", "姓名", "证件类型", "证件号码", "企业名称", "法人", "状态", "备注"],
    "移动设备": ["资产编号", "品牌", "型号", "系统", "系统版本", "序列号", "IMEI", "保管人", "状态", "备注"],
    "账号关联": ["平台", "账号标识", "达人编号", "手机号", "证件号码", "设备资产编号"],
}
PLATFORM_ALIASES = {
    "抖音": Platform.douyin,
    "douyin": Platform.douyin,
    "快手": Platform.kuaishou,
    "kuaishou": Platform.kuaishou,
    "小红书": Platform.xiaohongshu,
    "xiaohongshu": Platform.xiaohongshu,
    "视频号": Platform.wechat_channels,
    "wechat_channels": Platform.wechat_channels,
}


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _split_values(value: object) -> list[str]:
    return [part.strip() for part in re_split(_text(value)) if part.strip()]


def re_split(value: str) -> list[str]:
    return value.replace("；", ";").replace("，", ",").replace("、", ",").replace(";", ",").split(",")


def _status(value: str, default: str = "active") -> str:
    return {
        "在用": "active", "正常": "active", "active": "active",
        "临期": "expiring", "expiring": "expiring",
        "停机": "suspended", "suspended": "suspended",
        "维修": "repair", "repair": "repair",
        "退役": "retired", "retired": "retired",
        "归档": "archived", "archived": "archived",
    }.get(value.strip().lower(), default)


def _parse_workbook(db: Session, content: bytes) -> tuple[dict, list[dict], dict[str, int]]:
    if len(content) > 10 * 1024 * 1024:
        return {}, [{"sheet": "文件", "row": 0, "message": "文件不能超过 10MB"}], {}
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        return {}, [{"sheet": "文件", "row": 0, "message": "无法读取 Excel 文件"}], {}
    payload: dict[str, list[dict]] = {"talents": [], "phones": [], "identities": [], "devices": [], "links": []}
    errors: list[dict] = []
    counts: dict[str, int] = {}
    talent_codes: set[str] = set()
    phone_hashes: set[str] = set()
    document_hashes: set[str] = set()
    device_codes: set[str] = set()
    talent_device_codes: dict[str, str] = {}

    for sheet_name, headers in IMPORT_HEADERS.items():
        if sheet_name not in workbook.sheetnames:
            counts[sheet_name] = 0
            continue
        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)
        actual_headers = [_text(value) for value in next(rows, ())]
        if actual_headers[:len(headers)] != headers:
            errors.append({"sheet": sheet_name, "row": 1, "message": "表头与下载模板不一致"})
            counts[sheet_name] = 0
            continue
        row_count = 0
        for row_number, values in enumerate(rows, start=2):
            if not any(value not in (None, "") for value in values):
                continue
            row_count += 1
            cells = dict(zip(headers, values))
            try:
                if sheet_name == "达人档案":
                    item = TalentCreate(
                        code=_text(cells["达人编号"]), name=_text(cells["达人名称"]),
                        aliases=_split_values(cells["别名"]), owner_name=_text(cells["负责人"]) or "未分配",
                        note=_text(cells["备注"]),
                    )
                    if item.code in talent_codes or db.scalar(select(TalentProfile.id).where(TalentProfile.code == item.code)):
                        raise ValueError("达人编号重复")
                    talent_codes.add(item.code)
                    payload["talents"].append(item.model_dump(mode="json"))
                elif sheet_name == "手机号":
                    expires = cells["到期日"] or None
                    if hasattr(expires, "date"):
                        expires = expires.date()
                    item = PhoneCreate(
                        label=_text(cells["标签"]), number=_text(cells["手机号"]), carrier=_text(cells["运营商"]),
                        plan_name=_text(cells["套餐"]), status=_status(_text(cells["状态"])), expires_at=expires,
                        note=_text(cells["备注"]),
                    )
                    number_hash = fingerprint_value(item.number)
                    if number_hash in phone_hashes or db.scalar(select(PhoneAsset.id).where(PhoneAsset.number_hash == number_hash)):
                        raise ValueError("手机号重复")
                    phone_hashes.add(number_hash)
                    payload["phones"].append(item.model_dump(mode="json"))
                elif sheet_name == "实名主体":
                    subject = "company" if _text(cells["主体类型"]).lower() in {"企业", "公司", "company"} else "personal"
                    type_alias = {"身份证": "prc_id", "护照": "passport", "营业执照": "business_license"}
                    document_type = type_alias.get(_text(cells["证件类型"]), _text(cells["证件类型"]) or "prc_id")
                    item = IdentityCreate(
                        label=_text(cells["标签"]), subject_type=subject, name=_text(cells["姓名"]),
                        document_type=document_type, document_number=_text(cells["证件号码"]),
                        company_name=_text(cells["企业名称"]), legal_representative=_text(cells["法人"]),
                        status=_status(_text(cells["状态"])), note=_text(cells["备注"]),
                    )
                    document_hash = fingerprint_value(item.document_number)
                    if document_hash in document_hashes or db.scalar(select(IdentityAsset.id).where(IdentityAsset.document_number_hash == document_hash)):
                        raise ValueError("证件号码重复")
                    document_hashes.add(document_hash)
                    payload["identities"].append(item.model_dump(mode="json"))
                elif sheet_name == "移动设备":
                    item = DeviceCreate(
                        asset_code=_text(cells["资产编号"]), brand=_text(cells["品牌"]), model=_text(cells["型号"]),
                        os_name=_text(cells["系统"]), os_version=_text(cells["系统版本"]),
                        serial_number=_text(cells["序列号"]), imei=_text(cells["IMEI"]),
                        custodian=_text(cells["保管人"]), status=_status(_text(cells["状态"])), note=_text(cells["备注"]),
                    )
                    if item.asset_code in device_codes or db.scalar(select(MobileDevice.id).where(MobileDevice.asset_code == item.asset_code)):
                        raise ValueError("设备资产编号重复")
                    device_codes.add(item.asset_code)
                    payload["devices"].append(item.model_dump(mode="json"))
                else:
                    platform = PLATFORM_ALIASES.get(_text(cells["平台"]).lower())
                    if not platform:
                        raise ValueError("平台仅支持抖音、快手、小红书、视频号")
                    handle = _text(cells["账号标识"])
                    account = db.scalar(select(PlatformAccount).where(PlatformAccount.platform == platform, PlatformAccount.handle == handle))
                    if not account:
                        raise ValueError("找不到对应的平台账号")
                    talent_code = _text(cells["达人编号"])
                    linked_device_codes = _split_values(cells["设备资产编号"])
                    if len(linked_device_codes) > 1:
                        raise ValueError("每个IP只能指定一台当前登录设备")
                    if linked_device_codes and not talent_code:
                        raise ValueError("指定登录设备前必须填写达人编号")
                    if linked_device_codes:
                        previous_code = talent_device_codes.get(talent_code)
                        if previous_code and previous_code != linked_device_codes[0]:
                            raise ValueError("同一IP在导入文件中不能指定不同登录设备")
                        talent_device_codes[talent_code] = linked_device_codes[0]
                    payload["links"].append({
                        "account_id": account.id,
                        "talent_code": talent_code,
                        "phone": _text(cells["手机号"]),
                        "document_number": _text(cells["证件号码"]),
                        "device_codes": linked_device_codes,
                    })
            except Exception as exc:
                errors.append({"sheet": sheet_name, "row": row_number, "message": str(exc).splitlines()[0]})
        counts[sheet_name] = row_count
    return payload, errors, counts


@router.get("/import-template")
def download_import_template(
    _: Annotated[User, Depends(get_current_user)],
) -> StreamingResponse:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for sheet_name, headers in IMPORT_HEADERS.items():
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(headers)
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            font = copy(cell.font)
            font.bold = True
            cell.font = font
        for index, header in enumerate(headers, start=1):
            sheet.column_dimensions[chr(64 + index)].width = max(len(header) * 2 + 4, 14)
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="matrix-assets-import.xlsx"'},
    )


@router.post("/import/validate", response_model=ImportValidation)
async def validate_import(
    request: Request,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> ImportValidation:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="请上传 .xlsx 文件")
    payload, errors, counts = _parse_workbook(db, await file.read())
    valid_rows = sum(len(items) for items in payload.values())
    token = None
    if not errors and valid_rows:
        batch = MatrixImportBatch(
            payload_encrypted=encrypt_value(json.dumps(payload, ensure_ascii=False)),
            summary={"sheets": counts, "valid_rows": valid_rows},
            created_by=user.id,
        )
        db.add(batch)
        db.flush()
        token = batch.id
    write_audit(db, user=user, action="matrix.import.validate", resource_type="matrix_import", resource_id=token, detail={"valid_rows": valid_rows, "error_count": len(errors)}, request=request)
    db.commit()
    return ImportValidation(token=token, valid_rows=valid_rows, errors=errors, sheets=counts)


@router.post("/import/{batch_id}/commit")
def commit_import(
    batch_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(*EDITOR_ROLES))],
) -> dict:
    batch = db.get(MatrixImportBatch, batch_id)
    if not batch or batch.status != "validated":
        raise HTTPException(status_code=409, detail="导入预检不存在或已经提交")
    try:
        payload = json.loads(decrypt_value(batch.payload_encrypted))
    except Exception as exc:
        raise HTTPException(status_code=409, detail="导入预检数据无法读取，请重新上传") from exc
    talent_map = {item.code: item for item in db.scalars(select(TalentProfile))}
    phone_map = {item.number_hash: item for item in db.scalars(select(PhoneAsset))}
    identity_map = {item.document_number_hash: item for item in db.scalars(select(IdentityAsset))}
    device_map = {item.asset_code: item for item in db.scalars(select(MobileDevice))}
    try:
        for raw in payload.get("talents", []):
            item = TalentProfile(**TalentCreate(**raw).model_dump())
            db.add(item)
            db.flush()
            talent_map[item.code] = item
        for raw in payload.get("phones", []):
            item_payload = PhoneCreate(**raw)
            item = PhoneAsset(
                label=item_payload.label, number_encrypted=encrypt_value(item_payload.number),
                number_hash=fingerprint_value(item_payload.number), last_four=last_digits(item_payload.number),
                carrier=item_payload.carrier, plan_name=item_payload.plan_name, status=item_payload.status,
                expires_at=item_payload.expires_at, note=item_payload.note,
            )
            db.add(item)
            db.flush()
            phone_map[item.number_hash] = item
        for raw in payload.get("identities", []):
            item_payload = IdentityCreate(**raw)
            item = IdentityAsset(
                label=item_payload.label, subject_type=item_payload.subject_type,
                name_encrypted=encrypt_value(item_payload.name), name_mask="", document_type=item_payload.document_type,
                document_number_encrypted=encrypt_value(item_payload.document_number),
                document_number_hash=fingerprint_value(item_payload.document_number),
                document_last_four=last_digits(item_payload.document_number), company_name=item_payload.company_name,
                legal_representative_encrypted=encrypt_value(item_payload.legal_representative),
                status=item_payload.status, note=item_payload.note,
            )
            db.add(item)
            db.flush()
            identity_map[item.document_number_hash] = item
        for raw in payload.get("devices", []):
            item_payload = DeviceCreate(**raw)
            item = MobileDevice(
                asset_code=item_payload.asset_code, brand=item_payload.brand, model=item_payload.model,
                os_name=item_payload.os_name, os_version=item_payload.os_version,
                serial_encrypted=encrypt_value(item_payload.serial_number),
                serial_hash=fingerprint_value(item_payload.serial_number) if item_payload.serial_number else None,
                serial_last_four=last_digits(item_payload.serial_number), imei_encrypted=encrypt_value(item_payload.imei),
                imei_hash=fingerprint_value(item_payload.imei) if item_payload.imei else None,
                imei_last_four=last_digits(item_payload.imei), custodian=item_payload.custodian,
                status=item_payload.status, note=item_payload.note,
            )
            db.add(item)
            db.flush()
            device_map[item.asset_code] = item
        for link in payload.get("links", []):
            account_id = link["account_id"]
            talent = talent_map.get(link.get("talent_code"))
            if talent:
                bind_account_to_talent(db, account_id=account_id, talent_id=talent.id, user=user)
            if link.get("phone"):
                phone = phone_map.get(fingerprint_value(link["phone"]))
                if phone:
                    current = _active_phone_binding(db, account_id)
                    if current:
                        current.active = False
                        current.unbound_at = utc_now()
                    db.add(AccountPhoneBinding(account_id=account_id, phone_id=phone.id, changed_by=user.id))
            if link.get("document_number"):
                identity = identity_map.get(fingerprint_value(link["document_number"]))
                if identity:
                    current_identity = _active_identity_binding(db, account_id)
                    if current_identity:
                        current_identity.active = False
                        current_identity.unbound_at = utc_now()
                    db.add(AccountIdentityBinding(account_id=account_id, identity_id=identity.id, changed_by=user.id))
            if talent and link.get("device_codes"):
                device = device_map.get(link["device_codes"][0])
                if device:
                    assign_talent_device(
                        db,
                        talent_id=talent.id,
                        device_id=device.id,
                        user=user,
                    )
        batch.status = "committed"
        batch.committed_at = utc_now()
        write_audit(db, user=user, action="matrix.import.commit", resource_type="matrix_import", resource_id=batch.id, detail=batch.summary, request=request)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="导入过程中发现重复数据，未写入任何记录") from exc
    return {"status": "committed", **batch.summary}
