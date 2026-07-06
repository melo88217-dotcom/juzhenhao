from dataclasses import dataclass
from pathlib import Path
import socket
from typing import Callable, Protocol

import httpx

from .client import ExecutorClient
from .config import ExecutorSettings


class DiagnosticClient(Protocol):
    def heartbeat(self, hostname: str) -> dict: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class DiagnosticResult:
    ok: bool
    message: str
    requires_pairing: bool = False


def diagnose_startup(
    settings: ExecutorSettings,
    *,
    client_factory: Callable[[ExecutorSettings], DiagnosticClient] = ExecutorClient,
) -> DiagnosticResult:
    try:
        settings.validate_registration()
    except (RuntimeError, ValueError) as exc:
        return DiagnosticResult(False, str(exc))
    if settings.chrome_executable_path and not Path(settings.chrome_executable_path).is_file():
        return DiagnosticResult(False, f"Chrome 程序不存在：{settings.chrome_executable_path}")
    client = client_factory(settings)
    try:
        client.heartbeat(socket.gethostname())
        return DiagnosticResult(True, "服务器连接成功，终端 ID 与令牌有效")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            return DiagnosticResult(
                False,
                "终端 ID 或令牌无效，请在管理平台重新生成令牌",
                requires_pairing=True,
            )
        return DiagnosticResult(False, f"服务器返回错误：HTTP {exc.response.status_code}")
    except httpx.HTTPError as exc:
        return DiagnosticResult(False, f"无法连接管理服务器：{exc}")
    except Exception as exc:
        return DiagnosticResult(False, f"启动检查失败：{exc}")
    finally:
        client.close()
