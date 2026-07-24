from typing import Any
from pathlib import Path

import httpx

from .config import ExecutorSettings


def pair_executor(api_url: str, code: str, hostname: str) -> dict[str, Any]:
    response = httpx.post(
        f"{api_url.rstrip('/')}/executors/pair",
        json={"code": code.strip().upper(), "hostname": hostname},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


class ExecutorClient:
    def __init__(self, settings: ExecutorSettings):
        self.settings = settings
        self.client = httpx.Client(
            base_url=settings.executor_api_url,
            timeout=httpx.Timeout(30, connect=10),
            headers={
                "X-Executor-Id": settings.executor_id,
                "X-Executor-Token": settings.executor_token,
            },
        )

    def heartbeat(self, hostname: str) -> dict[str, Any]:
        response = self.client.post(
            "/executors/heartbeat",
            json={
                "hostname": hostname,
                "version": "0.1.0",
                "capabilities": ["open_login", "prepare_publish", "collect_account", "collect_interactions", "inspect_login_identity", "persistent_chrome_profiles"],
            },
        )
        response.raise_for_status()
        return response.json()

    def claim(self) -> dict[str, Any] | None:
        response = self.client.post("/executors/commands/claim")
        response.raise_for_status()
        return response.json()

    def download_material(self, url: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file() and destination.stat().st_size > 0:
            return destination
        temporary = destination.with_suffix(destination.suffix + ".part")
        with self.client.stream("GET", url) as response:
            response.raise_for_status()
            with temporary.open("wb") as target:
                for chunk in response.iter_bytes(1024 * 1024):
                    target.write(chunk)
        temporary.replace(destination)
        return destination

    def report(
        self,
        command_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
        requires_human_reason: str | None = None,
    ) -> None:
        response = self.client.post(
            f"/executors/commands/{command_id}/report",
            json={
                "status": status,
                "result": result or {},
                "error_message": error_message,
                "requires_human_reason": requires_human_reason,
            },
        )
        response.raise_for_status()

    def close(self) -> None:
        self.client.close()
