from __future__ import annotations

import base64
import hashlib
import hmac
import re

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings


def _raw_key() -> bytes:
    settings = get_settings()
    configured = settings.matrix_asset_encryption_key.strip()
    if configured:
        try:
            decoded = base64.urlsafe_b64decode(configured.encode("ascii"))
        except Exception as exc:
            raise RuntimeError("MATRIX_ASSET_ENCRYPTION_KEY must be a URL-safe base64 Fernet key") from exc
        if len(decoded) != 32:
            raise RuntimeError("MATRIX_ASSET_ENCRYPTION_KEY must decode to exactly 32 bytes")
        return decoded
    if settings.app_env != "development":
        raise RuntimeError("MATRIX_ASSET_ENCRYPTION_KEY is required")
    # Development remains restart-safe without weakening production validation.
    fallback = settings.jwt_secret or "development-only-matrix-asset-key"
    return hashlib.sha256(fallback.encode("utf-8")).digest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_raw_key()))


def normalize_sensitive(value: str) -> str:
    return re.sub(r"[\s\-]+", "", value).strip().lower()


def encrypt_value(value: str) -> str:
    clean = value.strip()
    if not clean:
        return ""
    return "v1:" + _fernet().encrypt(clean.encode("utf-8")).decode("ascii")


def decrypt_value(value: str | None) -> str:
    if not value:
        return ""
    if not value.startswith("v1:"):
        return ""
    try:
        return _fernet().decrypt(value[3:].encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        return ""


def fingerprint_value(value: str) -> str:
    normalized = normalize_sensitive(value)
    return hmac.new(_raw_key(), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def last_digits(value: str, length: int = 4) -> str:
    digits = "".join(character for character in value if character.isdigit())
    return digits[-length:]


def mask_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) >= 7:
        return f"{digits[:3]}****{digits[-4:]}"
    return "****" + digits[-4:]


def mask_name(value: str) -> str:
    clean = value.strip()
    if not clean:
        return "未填写"
    if len(clean) == 1:
        return clean + "*"
    return clean[0] + "*" * min(max(len(clean) - 1, 1), 3)


def mask_identifier(value: str) -> str:
    clean = normalize_sensitive(value).upper()
    if len(clean) <= 6:
        return "****" + clean[-2:]
    return f"{clean[:3]}********{clean[-4:]}"

