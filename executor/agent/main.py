import logging
import random
import socket
from copy import deepcopy
from pathlib import Path
from threading import Event
from typing import Any

import httpx

from .adapters import ADAPTERS
from .adapters.base import PageDiagnosticError
from .browser import BrowserManager
from .client import ExecutorClient
from .config import ExecutorSettings, load_executor_settings


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("zhiyamedia.executor")


def poll_delay(base_seconds: int, jitter_seconds: int, *, random_value: float | None = None) -> float:
    value = random.random() if random_value is None else random_value
    return max(1.0, base_seconds - jitter_seconds + (2 * jitter_seconds * value))


def materialize_publish_payload(payload: dict[str, Any], cache_root: Path, downloader) -> dict[str, Any]:
    local_payload = deepcopy(payload)
    asset = local_payload.get("asset", {})
    asset_id = str(asset.get("id") or "unknown-asset")
    asset_root = cache_root / asset_id
    video_url = asset.get("video_download_url")
    cover_url = asset.get("cover_download_url")
    if video_url:
        asset["video_path"] = str(downloader(video_url, asset_root / "video.mp4"))
    if cover_url:
        asset["cover_path"] = str(downloader(cover_url, asset_root / "cover.jpg"))
    return local_payload


class ExecutorAgent:
    def __init__(self, settings: ExecutorSettings):
        settings.validate_registration()
        self.settings = settings
        self.client = ExecutorClient(settings)
        self.browsers = BrowserManager(settings)

    def process(self, command: dict[str, Any]) -> None:
        platform = command.get("payload", {}).get("platform")
        account_id = command.get("account_id")
        if not platform or platform not in ADAPTERS or not account_id:
            self.client.report(command["id"], status="failed", error_message="命令缺少平台或账号信息")
            return
        try:
            if self.settings.executor_browser_mode == "manual":
                self._process_manual(command, platform, account_id)
                return
            context = self.browsers.context_for(account_id)
            adapter = ADAPTERS[platform](platform, context)
            if command["kind"] == "prepare_publish":
                payload = materialize_publish_payload(
                    command["payload"], self.settings.cache_root, self.client.download_material
                )
                result = adapter.prepare_publish(payload)
                self.client.report(
                    command["id"],
                    status="waiting_human",
                    result=result,
                    requires_human_reason="视频已上传，请人工填写标题、作品简介和话题后点击最终发布按钮",
                )
            elif command["kind"] == "open_login":
                result = adapter.open_login(command["payload"])
                self.client.report(
                    command["id"],
                    status="waiting_human",
                    result=result,
                    requires_human_reason="创作者后台已打开，请运营人员扫码或人工登录后执行补采验证",
                )
            elif command["kind"] == "collect_account":
                result = adapter.collect_account(command["payload"])
                self.client.report(
                    command["id"],
                    status="partial" if result.get("completeness") == "partial" else "completed",
                    result=result,
                    requires_human_reason=(
                        f"部分指标暂不可用：{', '.join(result.get('missing_metrics', []))}"
                        if result.get("completeness") == "partial" else None
                    ),
                )
            elif command["kind"] == "inspect_login_identity":
                result = adapter.inspect_login_identity(command["payload"])
                partial = result.get("completeness") != "complete"
                self.client.report(
                    command["id"],
                    status="partial" if partial else "completed",
                    result=result,
                    requires_human_reason=result.get("missing_reason") if partial else None,
                )
            elif command["kind"] == "collect_video":
                result = adapter.collect_video(command["payload"])
                self.client.report(command["id"], status="completed", result=result)
            elif command["kind"] == "collect_interactions":
                result = adapter.collect_interactions(command["payload"])
                partial = result.get("completeness") == "partial"
                self.client.report(
                    command["id"],
                    status="partial" if partial else "completed",
                    result=result,
                    requires_human_reason=result.get("missing_reason") if partial else None,
                )
            else:
                self.client.report(command["id"], status="failed", error_message=f"不支持的命令类型：{command['kind']}")
        except Exception as exc:  # The agent must report page/login failures rather than retry blindly.
            logger.exception("Command %s failed", command["id"])
            diagnostics: dict[str, Any] = exc.diagnostics if isinstance(exc, PageDiagnosticError) else {}
            if not diagnostics:
                try:
                    page = adapter._page()
                    diagnostics = adapter.diagnose_page_failure(page, str(exc))
                except Exception:
                    logger.warning("Unable to capture failure diagnostics for command %s", command["id"], exc_info=True)
            human_reason = diagnostics.get("operator_message") or "请在执行终端检查登录状态或平台页面变化"
            error_message = str(exc)
            if diagnostics and not isinstance(exc, PageDiagnosticError):
                error_message = (
                    f"{error_message}；{human_reason}；当前页面：{diagnostics.get('page_url', '')}；"
                    f"证据：{diagnostics.get('screenshot_path') or '截图保存失败'}"
                )
            self.client.report(
                command["id"],
                status="failed",
                result={"failure_diagnostics": diagnostics} if diagnostics else {},
                error_message=error_message,
                requires_human_reason=human_reason,
            )

    def _process_manual(self, command: dict[str, Any], platform: str, account_id: str) -> None:
        adapter_type = ADAPTERS[platform]
        if command["kind"] == "open_login":
            result = self.browsers.open_manual(
                account_id,
                adapter_type.spec.login_url or adapter_type.spec.data_url,
            )
            self.client.report(
                command["id"],
                status="waiting_human",
                result=result,
                requires_human_reason="已使用普通 Chrome 打开创作者后台，请人工登录；当前不会自动读取账号数据",
            )
        elif command["kind"] == "prepare_publish":
            result = self.browsers.open_manual(account_id, adapter_type.spec.publish_url)
            self.client.report(
                command["id"],
                status="completed",
                result=result,
                requires_human_reason="已使用普通 Chrome 打开发布页面，请人工上传、填写并完成最终发布",
            )
        elif command["kind"] in {"collect_account", "collect_video", "collect_interactions", "inspect_login_identity"}:
            self.client.report(
                command["id"],
                status="failed",
                error_message="普通 Chrome 人工模式暂不支持自动补采；请接入平台官方 API 或完成授权账号适配器验收",
                requires_human_reason="账号登录窗口可正常使用，但当前不能自动读取平台数据",
            )
        else:
            self.client.report(command["id"], status="failed", error_message=f"不支持的命令类型：{command['kind']}")

    def run(self, stop_event: Event | None = None) -> None:
        stop_event = stop_event or Event()
        self.browsers.start()
        logger.info("Executor %s started", self.settings.executor_name)
        try:
            while not stop_event.is_set():
                try:
                    self.client.heartbeat(socket.gethostname())
                    command = self.client.claim()
                    if command:
                        logger.info("Claimed %s command %s", command["kind"], command["id"])
                        self.process(command)
                    else:
                        stop_event.wait(
                            poll_delay(
                                self.settings.executor_poll_seconds,
                                self.settings.executor_poll_jitter_seconds,
                            )
                        )
                except httpx.HTTPError as exc:
                    logger.warning("Backend unavailable: %s", exc)
                    stop_event.wait(min(self.settings.executor_poll_seconds * 2, 60))
        except KeyboardInterrupt:
            logger.info("Executor stopped by operator")
        finally:
            self.browsers.close()
            self.client.close()


def main() -> None:
    ExecutorAgent(load_executor_settings()).run()


if __name__ == "__main__":
    main()
