from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..matrix_schemas import (
    AccountMatrixItem,
    DeviceOut,
    IdentityOut,
    MatrixOverview,
    MatrixStats,
    PhoneOut,
    RiskItem,
    SuggestionOut,
    TalentMatrixItem,
    TalentOut,
)
from ..models import (
    ACTIVE_PLATFORMS,
    AccountArchive,
    AccountDeviceBinding,
    AccountIdentityBinding,
    AccountPhoneBinding,
    ExecutorNode,
    IdentityAsset,
    MobileDevice,
    PhoneAsset,
    PlatformAccount,
    TalentAccountBinding,
    TalentAccountSuggestion,
    TalentDeviceBinding,
    TalentProfile,
    User,
    WebLoginObservation,
    utc_now,
)
from .executor_status import is_executor_online
from .sensitive_data import decrypt_value, mask_identifier, mask_name, mask_phone


def phone_out(db: Session, item: PhoneAsset) -> PhoneOut:
    count = len(list(db.scalars(select(AccountPhoneBinding.id).where(
        AccountPhoneBinding.phone_id == item.id,
        AccountPhoneBinding.active.is_(True),
    ))))
    return PhoneOut(
        id=item.id,
        label=item.label,
        masked_number=mask_phone(decrypt_value(item.number_encrypted)),
        last_four=item.last_four,
        carrier=item.carrier,
        plan_name=item.plan_name,
        status=item.status,
        expires_at=item.expires_at,
        note=item.note,
        archived_at=item.archived_at,
        account_count=count,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def identity_out(db: Session, item: IdentityAsset) -> IdentityOut:
    count = len(list(db.scalars(select(AccountIdentityBinding.id).where(
        AccountIdentityBinding.identity_id == item.id,
        AccountIdentityBinding.active.is_(True),
    ))))
    return IdentityOut(
        id=item.id,
        label=item.label,
        subject_type=item.subject_type,
        masked_name=mask_name(decrypt_value(item.name_encrypted)),
        document_type=item.document_type,
        masked_document_number=mask_identifier(decrypt_value(item.document_number_encrypted)),
        document_last_four=item.document_last_four,
        company_name=item.company_name,
        status=item.status,
        note=item.note,
        archived_at=item.archived_at,
        account_count=count,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def device_out(db: Session, item: MobileDevice) -> DeviceOut:
    account_count = len(list(db.scalars(select(AccountDeviceBinding.id).where(
        AccountDeviceBinding.device_id == item.id,
        AccountDeviceBinding.active.is_(True),
    ))))
    talent_count = len(list(db.scalars(select(TalentDeviceBinding.talent_id).where(
        TalentDeviceBinding.device_id == item.id,
    ))))
    return DeviceOut(
        id=item.id,
        asset_code=item.asset_code,
        brand=item.brand,
        model=item.model,
        os_name=item.os_name,
        os_version=item.os_version,
        masked_serial=mask_identifier(decrypt_value(item.serial_encrypted)) if item.serial_encrypted else "未填写",
        masked_imei=mask_identifier(decrypt_value(item.imei_encrypted)) if item.imei_encrypted else "未填写",
        custodian=item.custodian,
        status=item.status,
        note=item.note,
        archived_at=item.archived_at,
        active_account_count=account_count,
        active_talent_count=talent_count,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _sync_account_device_binding(
    db: Session,
    *,
    account_id: str,
    device_id: str | None,
    user_id: str | None,
) -> None:
    """Keep legacy account rows as derived history for the IP-level assignment."""
    now = utc_now()
    bindings = {
        item.device_id: item
        for item in db.scalars(
            select(AccountDeviceBinding).where(AccountDeviceBinding.account_id == account_id)
        )
    }
    for existing_device_id, binding in bindings.items():
        if binding.active and existing_device_id != device_id:
            binding.active = False
            binding.unbound_at = now
            binding.changed_by = user_id
    if not device_id:
        return
    current = bindings.get(device_id)
    if current:
        current.active = True
        current.last_seen_at = now
        current.unbound_at = None
        current.changed_by = user_id
    else:
        db.add(AccountDeviceBinding(
            account_id=account_id,
            device_id=device_id,
            changed_by=user_id,
        ))


def assign_talent_device(
    db: Session,
    *,
    talent_id: str,
    device_id: str | None,
    user: User,
) -> str | None:
    """Assign one current device to an IP; device_id may be shared by other IPs."""
    binding = db.get(TalentDeviceBinding, talent_id)
    previous_device_id = binding.device_id if binding else None
    now = utc_now()
    if device_id:
        if binding:
            binding.device_id = device_id
            binding.assigned_by = user.id
            binding.assigned_at = now
            binding.updated_at = now
        else:
            db.add(TalentDeviceBinding(
                talent_id=talent_id,
                device_id=device_id,
                assigned_by=user.id,
            ))
    elif binding:
        db.delete(binding)

    for account_id in db.scalars(
        select(TalentAccountBinding.account_id).where(
            TalentAccountBinding.talent_id == talent_id
        )
    ):
        _sync_account_device_binding(
            db,
            account_id=account_id,
            device_id=device_id,
            user_id=user.id,
        )
    return previous_device_id


def _normalize_identity(value: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (value or "").lower())


def compare_observed_identity(account: PlatformAccount, display_name: str, handle: str) -> str:
    expected_handle = _normalize_identity(account.handle.lstrip("@"))
    observed_handle = _normalize_identity(handle.lstrip("@"))
    if expected_handle and observed_handle:
        return "matched" if expected_handle == observed_handle else "mismatched"
    expected_name = _normalize_identity(account.display_name)
    observed_name = _normalize_identity(display_name)
    if expected_name and observed_name:
        return "matched" if expected_name == observed_name else "mismatched"
    return "unavailable"


def persist_login_observation(
    db: Session,
    *,
    account: PlatformAccount,
    command_id: str | None,
    result: dict,
) -> WebLoginObservation:
    identity = result.get("identity") if isinstance(result.get("identity"), dict) else result
    display_name = str(identity.get("display_name") or "")[:160]
    handle = str(identity.get("handle") or "")[:160]
    auto_status = compare_observed_identity(account, display_name, handle)
    latest = db.scalar(
        select(WebLoginObservation)
        .where(WebLoginObservation.account_id == account.id)
        .order_by(WebLoginObservation.detected_at.desc())
        .limit(1)
    )
    if auto_status == "unavailable" and latest and latest.auto_status != "unavailable":
        return latest
    review_status = "pending"
    if (
        latest
        and latest.review_status in {"confirmed_match", "confirmed_mismatch"}
        and _normalize_identity(latest.observed_handle) == _normalize_identity(handle)
        and _normalize_identity(latest.observed_display_name) == _normalize_identity(display_name)
        and latest.auto_status == auto_status
    ):
        review_status = latest.review_status
    observation = WebLoginObservation(
        account_id=account.id,
        command_id=command_id,
        observed_display_name=display_name,
        observed_handle=handle,
        avatar_url=identity.get("avatar_url"),
        page_url=str(identity.get("page_url") or result.get("page_url") or "")[:500],
        auto_status=auto_status,
        review_status=review_status,
        raw_payload={
            "source": identity.get("source") or result.get("source") or "executor",
            "confidence": identity.get("confidence") or result.get("confidence"),
        },
    )
    db.add(observation)
    return observation


def _effective_login_status(observation: WebLoginObservation | None) -> str:
    if not observation:
        return "unavailable"
    if observation.review_status == "confirmed_match":
        return "matched"
    if observation.review_status == "confirmed_mismatch":
        return "mismatched"
    if observation.auto_status == "mismatched":
        return "mismatched"
    if observation.auto_status == "unavailable":
        return "unavailable"
    return "pending"


def _active_accounts(db: Session) -> list[PlatformAccount]:
    archived_ids = select(AccountArchive.account_id)
    return list(db.scalars(
        select(PlatformAccount)
        .where(
            PlatformAccount.platform.in_(ACTIVE_PLATFORMS),
            ~PlatformAccount.id.in_(archived_ids),
        )
        .order_by(PlatformAccount.created_at.desc())
    ))


def _latest_observations(db: Session, account_ids: list[str]) -> dict[str, WebLoginObservation]:
    latest: dict[str, WebLoginObservation] = {}
    if not account_ids:
        return latest
    for item in db.scalars(
        select(WebLoginObservation)
        .where(WebLoginObservation.account_id.in_(account_ids))
        .order_by(WebLoginObservation.detected_at.desc())
    ):
        latest.setdefault(item.account_id, item)
    return latest


def build_overview(
    db: Session,
    *,
    keyword: str | None = None,
    platform: str | None = None,
    login_status: str | None = None,
) -> MatrixOverview:
    accounts = _active_accounts(db)
    account_ids = [item.id for item in accounts]
    talents = list(db.scalars(
        select(TalentProfile).where(TalentProfile.status == "active").order_by(TalentProfile.code)
    ))
    talent_by_id = {item.id: item for item in talents}
    account_by_id = {item.id: item for item in accounts}
    talent_bindings = list(db.scalars(select(TalentAccountBinding)))
    talent_account_ids = {item.account_id for item in talent_bindings}
    accounts_by_talent: dict[str, list[PlatformAccount]] = defaultdict(list)
    for binding in talent_bindings:
        if binding.account_id in account_by_id and binding.talent_id in talent_by_id:
            accounts_by_talent[binding.talent_id].append(account_by_id[binding.account_id])
    talent_device_bindings = {
        item.talent_id: item.device_id
        for item in db.scalars(select(TalentDeviceBinding))
    }

    phone_bindings = {
        item.account_id: item.phone_id
        for item in db.scalars(select(AccountPhoneBinding).where(AccountPhoneBinding.active.is_(True)))
    }
    identity_bindings = {
        item.account_id: item.identity_id
        for item in db.scalars(select(AccountIdentityBinding).where(AccountIdentityBinding.active.is_(True)))
    }
    device_bindings: dict[str, list[str]] = defaultdict(list)
    for item in db.scalars(select(AccountDeviceBinding).where(AccountDeviceBinding.active.is_(True))):
        device_bindings[item.account_id].append(item.device_id)
    phones = {item.id: item for item in db.scalars(select(PhoneAsset))}
    identities = {item.id: item for item in db.scalars(select(IdentityAsset))}
    devices = {item.id: item for item in db.scalars(select(MobileDevice))}
    executors = {item.id: item for item in db.scalars(select(ExecutorNode))}
    observations = _latest_observations(db, account_ids)

    def account_item(account: PlatformAccount) -> AccountMatrixItem:
        observation = observations.get(account.id)
        phone = phones.get(phone_bindings.get(account.id, ""))
        identity = identities.get(identity_bindings.get(account.id, ""))
        account_devices = [devices[item_id] for item_id in device_bindings.get(account.id, []) if item_id in devices]
        executor = executors.get(account.executor_id or "")
        return AccountMatrixItem(
            id=account.id,
            platform=account.platform,
            display_name=account.display_name,
            handle=account.handle,
            login_valid=account.login_valid,
            executor_name=executor.name if executor else "",
            executor_status="online" if is_executor_online(executor) else ("offline" if executor else "unbound"),
            phone=phone_out(db, phone) if phone else None,
            identity=identity_out(db, identity) if identity else None,
            devices=[device_out(db, item) for item in account_devices],
            login_status=_effective_login_status(observation),
            observed_display_name=observation.observed_display_name if observation else "",
            observed_handle=observation.observed_handle if observation else "",
            observed_at=observation.detected_at if observation else None,
        )

    matrix: list[TalentMatrixItem] = []
    required_platforms = {item.value for item in ACTIVE_PLATFORMS}
    for talent in talents:
        talent_accounts = [account_item(item) for item in accounts_by_talent.get(talent.id, [])]
        talent_device = devices.get(talent_device_bindings.get(talent.id, ""))
        platform_values = {item.platform.value for item in talent_accounts}
        statuses = {item.login_status for item in talent_accounts}
        aggregate_status = (
            "mismatched" if "mismatched" in statuses else
            "pending" if "pending" in statuses else
            "matched" if statuses and statuses == {"matched"} else
            "unavailable"
        )
        item = TalentMatrixItem(
            **TalentOut.model_validate(talent).model_dump(),
            accounts=talent_accounts,
            platform_count=len(platform_values),
            platform_coverage_complete=required_platforms.issubset(platform_values),
            login_status=aggregate_status,
            phone_count=len({entry.phone.id for entry in talent_accounts if entry.phone}),
            identity_count=len({entry.identity.id for entry in talent_accounts if entry.identity}),
            device=device_out(db, talent_device) if talent_device else None,
            device_count=1 if talent_device else 0,
        )
        if keyword:
            search = _normalize_identity(" ".join([item.name, item.code, *item.aliases, *[a.display_name for a in talent_accounts]]))
            if _normalize_identity(keyword) not in search:
                continue
        if platform and not any(entry.platform.value == platform for entry in talent_accounts):
            continue
        if login_status and item.login_status != login_status:
            continue
        matrix.append(item)

    unassigned = [account_item(item) for item in accounts if item.id not in talent_account_ids]
    risks: list[RiskItem] = []
    today = date.today()
    for talent in talents:
        talent_accounts = [account_item(item) for item in accounts_by_talent.get(talent.id, [])]
        for account in talent_accounts:
            detail = f"{talent.name} · {account.display_name}"
            if not account.phone:
                risks.append(RiskItem(id=f"phone-{account.id}", type="missing_phone", tone="warning", title="账号未绑定手机号", detail=detail, talent_id=talent.id, account_id=account.id))
            if not account.identity:
                risks.append(RiskItem(id=f"identity-{account.id}", type="missing_identity", tone="warning", title="账号未绑定实名", detail=detail, talent_id=talent.id, account_id=account.id))
            if account.login_status == "mismatched":
                risks.append(RiskItem(id=f"login-{account.id}", type="login_mismatch", tone="danger", title="网页登录身份不一致", detail=detail, talent_id=talent.id, account_id=account.id))
        if not devices.get(talent_device_bindings.get(talent.id, "")):
            risks.append(RiskItem(
                id=f"device-{talent.id}",
                type="missing_device",
                tone="info",
                title="IP未指定登录设备",
                detail=f"{talent.name} · 请选择当前登录设备",
                talent_id=talent.id,
            ))
    for phone in phones.values():
        if phone.archived_at:
            continue
        if phone.status == "suspended":
            risks.append(RiskItem(id=f"phone-status-{phone.id}", type="phone_suspended", tone="danger", title="手机号已停机", detail=f"尾号 {phone.last_four}"))
        elif phone.status == "expiring" or (phone.expires_at and phone.expires_at <= today + timedelta(days=7)):
            days = max((phone.expires_at - today).days, 0) if phone.expires_at else 7
            risks.append(RiskItem(id=f"phone-expire-{phone.id}", type="phone_expiring", tone="warning", title="手机号即将停机", detail=f"尾号 {phone.last_four} · {days} 天后"))
    pending_suggestions = len(list(db.scalars(select(TalentAccountSuggestion.id).where(TalentAccountSuggestion.status == "pending"))))
    if pending_suggestions:
        risks.append(RiskItem(id="mapping-suggestions", type="mapping_suggestion", tone="info", title="待确认智能匹配", detail=f"{pending_suggestions} 条账号映射建议"))

    complete_count = sum(1 for item in matrix if item.platform_coverage_complete)
    stats = MatrixStats(
        talents=len(talents),
        accounts=len(accounts),
        coverage_rate=round(complete_count / len(talents) * 100) if talents else 0,
        login_pending=sum(1 for item in accounts if _effective_login_status(observations.get(item.id)) in {"pending", "mismatched"}),
        active_phones=sum(1 for item in phones.values() if item.status == "active" and not item.archived_at),
        active_devices=sum(1 for item in devices.values() if item.status == "active" and not item.archived_at),
    )
    return MatrixOverview(
        stats=stats,
        talents=matrix,
        unassigned_accounts=unassigned,
        risks=risks,
        pending_suggestions=pending_suggestions,
    )


def refresh_suggestions(db: Session) -> list[TalentAccountSuggestion]:
    accounts = _active_accounts(db)
    bound_ids = set(db.scalars(select(TalentAccountBinding.account_id)))
    talents = list(db.scalars(select(TalentProfile).where(TalentProfile.status == "active")))
    existing = {
        (item.account_id, item.talent_id): item
        for item in db.scalars(select(TalentAccountSuggestion))
    }
    for account in accounts:
        if account.id in bound_ids:
            continue
        account_values = {
            _normalize_identity(value)
            for value in (account.display_name, account.handle, account.group_name, account.project_name)
            if _normalize_identity(value)
        }
        for talent in talents:
            talent_values = {
                _normalize_identity(value)
                for value in (talent.name, talent.code, *talent.aliases)
                if _normalize_identity(value)
            }
            score = 0
            reasons: list[str] = []
            if account_values.intersection(talent_values):
                score = 100
                reasons.append("账号名称或标识完全一致")
            elif any(left in right or right in left for left in account_values for right in talent_values if min(len(left), len(right)) >= 3):
                score = 88
                reasons.append("账号名称与达人别名高度相似")
            if score < 80:
                continue
            suggestion = existing.get((account.id, talent.id))
            if suggestion:
                if suggestion.status != "rejected":
                    suggestion.score = score
                    suggestion.reasons = reasons
                    suggestion.status = "pending"
                continue
            db.add(TalentAccountSuggestion(
                account_id=account.id,
                talent_id=talent.id,
                score=score,
                reasons=reasons,
            ))
    db.flush()
    return list(db.scalars(
        select(TalentAccountSuggestion)
        .where(TalentAccountSuggestion.status == "pending")
        .order_by(TalentAccountSuggestion.score.desc(), TalentAccountSuggestion.created_at.desc())
    ))


def suggestion_out(db: Session, item: TalentAccountSuggestion) -> SuggestionOut:
    account = db.get(PlatformAccount, item.account_id)
    talent = db.get(TalentProfile, item.talent_id)
    return SuggestionOut(
        id=item.id,
        account_id=item.account_id,
        account_name=account.display_name if account else "已删除账号",
        platform=account.platform if account else ACTIVE_PLATFORMS[0],
        talent_id=item.talent_id,
        talent_name=talent.name if talent else "已删除达人",
        score=item.score,
        reasons=item.reasons,
        status=item.status,
        created_at=item.created_at,
    )


def bind_account_to_talent(db: Session, *, account_id: str, talent_id: str, user: User) -> TalentAccountBinding:
    existing = db.get(TalentAccountBinding, account_id)
    if existing:
        existing.talent_id = talent_id
        existing.confirmed_by = user.id
        existing.confirmed_at = utc_now()
        binding = existing
    else:
        binding = TalentAccountBinding(account_id=account_id, talent_id=talent_id, confirmed_by=user.id)
        db.add(binding)
    for suggestion in db.scalars(select(TalentAccountSuggestion).where(TalentAccountSuggestion.account_id == account_id)):
        suggestion.status = "confirmed" if suggestion.talent_id == talent_id else "rejected"
        suggestion.reviewed_by = user.id
        suggestion.reviewed_at = utc_now()
    talent_device = db.get(TalentDeviceBinding, talent_id)
    _sync_account_device_binding(
        db,
        account_id=account_id,
        device_id=talent_device.device_id if talent_device else None,
        user_id=user.id,
    )
    return binding
