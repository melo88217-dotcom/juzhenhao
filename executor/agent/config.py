import json
import os
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

from .credential_store import protect_secret, unprotect_secret


class ExecutorSettings(BaseSettings):
    executor_api_url: str = ""
    executor_id: str = ""
    executor_token: str = ""
    executor_name: str = "运营电脑-01"
    executor_poll_seconds: int = 8
    executor_poll_jitter_seconds: int = 3
    executor_browser_mode: str = "manual"
    chrome_executable_path: str = ""
    profile_root: Path = Path("./executor/profiles")
    cache_root: Path = Path("./executor/cache")
    headless: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    def validate_registration(self) -> None:
        if not self.executor_id or not self.executor_token:
            raise RuntimeError("请先在管理后台注册执行端，并配置 EXECUTOR_ID 与 EXECUTOR_TOKEN")
        if not self.executor_api_url.lower().startswith(("http://", "https://")):
            raise ValueError("执行端服务器地址必须使用 HTTP 或 HTTPS")
        if self.executor_browser_mode not in {"manual", "automated"}:
            raise ValueError("EXECUTOR_BROWSER_MODE 只能是 manual 或 automated")


def default_config_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home())
    return root / "ZhiyamediaExecutor" / "config.json"


def save_executor_config(path: Path, values: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_values = dict(values)
    token = safe_values.pop("executor_token", "")
    if token:
        safe_values["executor_token_protected"] = protect_secret(str(token))
    path.write_text(json.dumps(safe_values, ensure_ascii=False, indent=2), encoding="utf-8")


def load_executor_settings(path: Path | None = None) -> ExecutorSettings:
    config_path = path or default_config_path()
    values: dict[str, Any] = {}
    if config_path.exists():
        values = json.loads(config_path.read_text(encoding="utf-8"))
    protected_token = values.pop("executor_token_protected", "")
    if protected_token:
        values["executor_token"] = unprotect_secret(protected_token)
    for field_name in ExecutorSettings.model_fields:
        env_name = field_name.upper()
        if env_name in os.environ:
            values[field_name] = os.environ[env_name]
    values.setdefault("profile_root", str(config_path.parent / "profiles"))
    values.setdefault("cache_root", str(config_path.parent / "cache"))
    settings = ExecutorSettings(**values)
    settings.executor_api_url = settings.executor_api_url.rstrip("/")
    settings.validate_registration()
    return settings
