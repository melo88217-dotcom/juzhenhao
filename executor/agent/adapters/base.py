from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Error as PlaywrightError, Page, TimeoutError as PlaywrightTimeoutError

from .interactions import extract_interactions


HUMAN_CHALLENGE_TEXT = ("验证码", "安全验证", "扫码登录", "重新登录", "账号存在风险")
METRIC_KEYS = {
    "followers": {"followers", "follower_count", "fans", "fans_count", "粉丝数", "粉丝量"},
    "plays": {"plays", "play_count", "view_count", "播放量", "观看量"},
    "likes": {"likes", "like_count", "点赞量", "获赞数"},
    "comments": {"comments", "comment_count", "评论量", "评论数"},
    "shares": {"shares", "share_count", "分享量", "分享数"},
    "published_count": {"published_count", "item_count", "video_count", "作品数", "发布数"},
}


class PageDiagnosticError(RuntimeError):
    def __init__(self, message: str, diagnostics: dict[str, str]) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics


def parse_metric_number(value: str) -> int | None:
    normalized = value.strip().replace(",", "").replace("，", "")
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([万亿]?)", normalized)
    if not match:
        return None
    number = float(match.group(1))
    multiplier = {"": 1, "万": 10_000, "亿": 100_000_000}[match.group(2)]
    return int(number * multiplier)


def extract_metrics_from_json(payload: Any) -> dict[str, int | None]:
    metrics: dict[str, int | None] = {}

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized_key = str(key).lower()
                for metric, aliases in METRIC_KEYS.items():
                    if metric not in metrics and normalized_key in aliases:
                        if isinstance(item, (int, float)):
                            metrics[metric] = int(item)
                        elif isinstance(item, str):
                            metrics[metric] = parse_metric_number(item)
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(payload)
    return metrics


def extract_videos_from_json(payload: Any) -> list[dict[str, Any]]:
    videos: dict[str, dict[str, Any]] = {}

    def first(item: dict[str, Any], keys: tuple[str, ...]) -> Any:
        return next((item[key] for key in keys if item.get(key) not in (None, "")), None)

    def metric(item: dict[str, Any], keys: tuple[str, ...]) -> int | None:
        value = first(item, keys)
        if isinstance(value, (int, float)):
            return int(value)
        return parse_metric_number(value) if isinstance(value, str) else None

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            video_id = first(value, ("platform_video_id", "item_id", "aweme_id", "video_id", "note_id", "id"))
            title = first(value, ("title", "caption", "desc", "name"))
            published = first(value, ("published_at", "publish_time", "create_time", "created_at"))
            if video_id and title and published is not None:
                if isinstance(published, (int, float)):
                    timestamp = float(published) / 1000 if published > 10_000_000_000 else float(published)
                    published_at = datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()
                else:
                    published_at = str(published)
                videos[str(video_id)] = {
                    "platform_video_id": str(video_id),
                    "title": str(title),
                    "published_at": published_at,
                    "plays": metric(value, ("plays", "play_count", "view_count")),
                    "likes": metric(value, ("likes", "like_count")),
                    "comments": metric(value, ("comments", "comment_count")),
                    "shares": metric(value, ("shares", "share_count")),
                    "is_published": not bool(first(value, ("is_private", "is_deleted", "is_delete"))),
                    "platform_url": first(value, ("platform_url", "share_url", "url")),
                }
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    return list(videos.values())


@dataclass(frozen=True)
class PlatformSpec:
    name: str
    publish_url: str
    data_url: str
    selector_version: str
    login_url: str | None = None
    validation_status: str = "pending_authorized_account"
    title_selectors: tuple[str, ...] = ()
    description_selectors: tuple[str, ...] = ()
    combined_publish_text: bool = False
    publish_entry_texts: tuple[str, ...] = ()
    metric_selectors: dict[str, tuple[str, ...]] = field(default_factory=dict)
    video_row_selectors: tuple[str, ...] = ()


class BasePlatformAdapter:
    """保守型网页适配器：遇到不确定页面立即停下，永不点击最终发布按钮。"""

    spec: PlatformSpec

    def __init__(self, platform: str, context: BrowserContext):
        self.platform = platform
        self.context = context

    def _page(self) -> Page:
        return self.context.pages[-1] if self.context.pages else self.context.new_page()

    def _challenge_reason(self, page: Page) -> str | None:
        text = page.locator("body").first.inner_text(timeout=5_000)
        return next((item for item in HUMAN_CHALLENGE_TEXT if item in text), None)

    def _parse_visible_metrics(self, page: Page) -> dict[str, Any]:
        return {}

    def _wait_for_account_data(self, page: Page) -> None:
        page.wait_for_timeout(2_000)

    def _is_account_metric_response(self, _url: str) -> bool:
        return True

    def _extract_captured_metrics(self, captured: list[tuple[str, Any]]) -> dict[str, int | None]:
        metrics: dict[str, int | None] = {}
        for url, response_payload in captured:
            if not self._is_account_metric_response(url):
                continue
            for metric, value in extract_metrics_from_json(response_payload).items():
                if metric not in metrics or metrics[metric] is None:
                    metrics[metric] = value
        return metrics

    def _navigate_to_data_page(self, page: Page) -> None:
        try:
            page.goto(self.spec.data_url, wait_until="domcontentloaded", timeout=60_000)
        except PlaywrightError as exc:
            current = urlsplit(page.url)
            target = urlsplit(self.spec.data_url)
            same_target = (current.scheme, current.netloc, current.path.rstrip("/")) == (
                target.scheme,
                target.netloc,
                target.path.rstrip("/"),
            )
            if "interrupted by another navigation" not in str(exc) or not same_target:
                raise
            page.wait_for_load_state("domcontentloaded", timeout=60_000)

    @staticmethod
    def _fill_first(page: Page, selectors: tuple[str, ...], value: str) -> bool:
        if not value:
            return True
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if locator.count() and locator.is_visible(timeout=1_000):
                    locator.fill(value)
                    actual = locator.evaluate(
                        "element => 'value' in element ? element.value : element.innerText"
                    )
                    normalize = lambda text: str(text or "").replace("\r\n", "\n").strip()
                    return normalize(actual) == normalize(value)
            except PlaywrightTimeoutError:
                continue
        return False

    def _publish_fields(self, asset: dict[str, Any]) -> tuple[str, str]:
        title = str(asset.get("title") or "").strip()
        description = str(asset.get("description") or "").strip()
        if not self.spec.combined_publish_text:
            return title, description
        topics = [
            value if value.startswith("#") else f"#{value}"
            for item in asset.get("topics", [])
            if (value := str(item).strip().lstrip("#").strip())
        ]
        topic_line = " ".join(topics)
        return "", "\n".join(value for value in (title, description, topic_line) if value)

    def _evidence(self, page: Page, reason: str) -> dict[str, str]:
        root = Path(os.environ.get("EXECUTOR_EVIDENCE_ROOT", "")) if os.environ.get("EXECUTOR_EVIDENCE_ROOT") else Path.home() / "ZhiyamediaExecutor" / "evidence"
        root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        screenshot = root / f"{self.platform}-{stamp}.png"
        try:
            page.screenshot(path=str(screenshot), full_page=True)
            screenshot_path = str(screenshot)
        except Exception:
            screenshot_path = ""
        return {"reason": reason, "page_url": page.url, "screenshot_path": screenshot_path}

    def diagnose_page_failure(self, page: Page, reason: str) -> dict[str, str]:
        """Capture a minimal, operator-safe diagnosis for a stopped browser command."""
        try:
            body_text = page.locator("body").first.inner_text(timeout=3_000)
        except (PlaywrightTimeoutError, PlaywrightError, AttributeError):
            body_text = ""
        try:
            page_title = page.title()
        except (PlaywrightTimeoutError, PlaywrightError, AttributeError):
            page_title = ""
        current_url = getattr(page, "url", "")
        challenge = next((item for item in HUMAN_CHALLENGE_TEXT if item in body_text), None)
        login_markers = ("登录", "登录抖音", "手机扫码", "请先登录")
        is_login_page = "/login" in current_url.lower() or any(item in body_text for item in login_markers)
        if is_login_page:
            state = "login_required"
            operator_message = "账号登录态已失效或未保存，请在执行端 Chrome 登录后重试"
        elif challenge:
            state = "human_verification_required"
            operator_message = f"检测到平台人工验证（{challenge}），请在执行端 Chrome 完成验证后重试"
        else:
            state = "unexpected_page"
            operator_message = "未进入预期数据页，可能是平台页面改版或访问受限，请查看失败截图"
        evidence = self._evidence(page, reason)
        return {
            **evidence,
            "page_title": page_title[:120],
            "state": state,
            "operator_message": operator_message,
        }

    def check_login(self) -> dict[str, Any]:
        page = self._page()
        challenge = self._challenge_reason(page)
        return {"logged_in": challenge is None, "requires_human_reason": challenge}

    def collect_interactions(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Read only the newest inbox/comment responses; never sends or mutates platform data."""
        page = self._page()
        captured: list[tuple[str, str, Any]] = []
        visible_messages: list[dict[str, Any]] = []
        current_source = ""

        def capture(response: Any) -> None:
            try:
                content_type = response.headers.get("content-type", "")
                if "json" not in content_type:
                    return
                url = response.url.lower()
                if current_source and any(word in url for word in ("message", "chat", "im/", "comment", "reply", "notice")):
                    captured.append((current_source, url, response.json()))
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.spec.data_url, wait_until="domcontentloaded", timeout=60_000)
            challenge = self._challenge_reason(page)
            if challenge:
                raise RuntimeError(f"需要人工处理：{challenge}")
            visited: set[str] = set()

            def click_first(labels: tuple[str, ...]) -> str | None:
                for label in labels:
                    locator = page.get_by_text(label, exact=True).first
                    try:
                        if locator.count() and locator.is_visible(timeout=1_000):
                            locator.click()
                            page.wait_for_timeout(2_000)
                            visited.add(label)
                            return label
                    except PlaywrightTimeoutError:
                        continue
                return None

            requested = set(payload.get("types") or ())
            child_labels = ("私信管理", "评论管理")
            children_visible = any(
                page.get_by_text(label, exact=True).first.is_visible(timeout=500)
                for label in child_labels
                if page.get_by_text(label, exact=True).first.count()
            )
            if not children_visible:
                click_first(("互动管理",))

            if "direct_message" in requested:
                current_source = "direct_message"
                if click_first(("私信管理", "消息中心", "私信")):
                    try:
                        page.locator("li.semi-list-item").first.wait_for(state="visible", timeout=10_000)
                    except PlaywrightTimeoutError:
                        pass
                    visible_messages.extend(self._parse_visible_interactions(page, "direct_message"))
            if requested.intersection({"comment", "comment_reply"}):
                current_source = "comment"
                if click_first(("评论管理", "评论")):
                    visible_messages.extend(self._parse_visible_interactions(page, "comment"))
        finally:
            page.remove_listener("response", capture)

        messages: dict[str, dict[str, Any]] = {}
        for item in visible_messages:
            messages[item["platform_message_id"]] = item
        for source, _url, body in captured:
            for item in extract_interactions(body, source):
                if item["interaction_type"] in set(payload.get("types") or ()):
                    messages[item["platform_message_id"]] = item
        return {
            "messages": list(messages.values()),
            "captured_responses": len(captured),
            "visited_entries": sorted(visited),
            "read_only": True,
            "completeness": "complete" if visited.intersection({"私信管理", "消息中心", "私信"}) and (captured or visible_messages) else "partial",
            "missing_reason": None if visited.intersection({"私信管理", "消息中心", "私信"}) and (captured or visible_messages) else "未进入私信管理或未读取到私信列表，请人工检查页面结构",
        }

    def _parse_visible_interactions(self, _page: Page, _source: str) -> list[dict[str, Any]]:
        return []

    def preflight_publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        asset = payload.get("asset", {})
        video_path = Path(str(asset.get("video_path", ""))).resolve()
        if not video_path.is_file():
            return {"ok": False, "reason": f"执行端无法访问视频文件：{video_path}"}
        return {"ok": True, "video_path": str(video_path)}

    def prepare_publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        preflight = self.preflight_publish(payload)
        if not preflight["ok"]:
            raise RuntimeError(preflight["reason"])
        page = self._page()
        navigation_error = None
        try:
            page.goto(self.spec.publish_url, wait_until="domcontentloaded", timeout=60_000)
        except PlaywrightError as exc:
            navigation_error = str(exc)
        page.bring_to_front()
        upload = page.locator("input[type='file'][accept*='video'], input[type='file']").first
        try:
            upload.wait_for(state="attached", timeout=45_000)
        except PlaywrightTimeoutError:
            for entry_text in self.spec.publish_entry_texts:
                entry = page.get_by_text(entry_text, exact=True).first
                try:
                    if entry.count() and entry.is_visible(timeout=1_000):
                        entry.click()
                        upload.wait_for(state="attached", timeout=45_000)
                        break
                except PlaywrightTimeoutError:
                    continue
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        if not upload.count():
            evidence = self._evidence(page, "未找到视频上传控件")
            detail = f"；导航信息：{navigation_error}" if navigation_error else ""
            raise RuntimeError(f"页面加载超时或结构已变化：未找到视频上传控件；证据：{evidence['screenshot_path']}{detail}")
        upload.set_input_files(preflight["video_path"])
        return {
            "page_ready": True,
            "platform": self.platform,
            "selector_version": self.spec.selector_version,
            "video_uploaded": True,
            "title_filled": False,
            "description_filled": False,
            "final_publish_clicked": False,
        }

    def open_login(self, _: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        page.goto(self.spec.login_url or self.spec.data_url, wait_until="domcontentloaded", timeout=60_000)
        page.bring_to_front()
        return {"platform": self.platform, "credentials_filled": False, "waiting_for_human_login": True}

    def _read_identity_from_page(self, page: Page) -> dict[str, Any]:
        display_name = ""
        for selector in (
            "[data-testid*='user-name']",
            "[data-testid*='nickname']",
            "[class*='userName']",
            "[class*='user-name']",
            "[class*='nickname']",
            "[class*='account-name']",
            "[class*='userInfo'] [class*='name']",
            "header [class*='name']",
        ):
            try:
                locator = page.locator(selector).first
                visible = locator.is_visible(timeout=500) if hasattr(locator, "is_visible") else True
                if locator.count() and visible:
                    candidate = locator.inner_text(timeout=1_000).strip()
                    if 1 <= len(candidate) <= 80 and "登录" not in candidate:
                        display_name = candidate.splitlines()[0].strip()
                        break
            except (AttributeError, PlaywrightTimeoutError, PlaywrightError):
                continue

        body_text = ""
        try:
            body_text = page.locator("body").inner_text(timeout=2_000)
        except (PlaywrightTimeoutError, PlaywrightError):
            pass
        handle = ""
        for pattern in (
            r"(?:抖音号|快手号|小红书号|微信号|账号ID|帐号ID|用户ID)[：:\s]*([A-Za-z0-9._-]{3,80})",
            r"(?:账号|帐号)[：:]\s*@?([A-Za-z0-9._-]{3,80})",
        ):
            match = re.search(pattern, body_text, re.IGNORECASE)
            if match:
                handle = match.group(1).strip()
                break

        avatar_url = None
        for selector in (
            "[data-testid*='avatar'] img",
            "[class*='avatar'] img",
            "header img[src]",
        ):
            try:
                locator = page.locator(selector).first
                if locator.count():
                    source = locator.get_attribute("src", timeout=1_000)
                    if source and not source.startswith("data:"):
                        avatar_url = source
                        break
            except (AttributeError, PlaywrightTimeoutError, PlaywrightError):
                continue

        return {
            "display_name": display_name,
            "handle": handle,
            "avatar_url": avatar_url,
            "page_url": page.url,
            "source": "creator_web_visible_profile",
            "confidence": "high" if handle else "medium" if display_name else "unavailable",
        }

    def inspect_login_identity(self, _: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        self._navigate_to_data_page(page)
        page.bring_to_front()
        challenge = self._challenge_reason(page)
        if challenge:
            return {
                "identity": {},
                "completeness": "partial",
                "missing_reason": challenge,
                "page_url": page.url,
            }
        identity = self._read_identity_from_page(page)
        available = bool(identity.get("handle") or identity.get("display_name"))
        return {
            "identity": identity,
            "completeness": "complete" if available else "partial",
            "missing_reason": None if available else "当前平台页面未显示可识别的账号昵称或账号标识",
            "page_url": page.url,
            "read_only": True,
        }

    def collect_account(self, _: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        captured: list[tuple[str, Any]] = []

        def capture_response(response: Any) -> None:
            try:
                content_type = response.headers.get("content-type", "")
                if "json" in content_type:
                    captured.append((response.url, response.json()))
            except Exception:
                return

        page.on("response", capture_response)
        try:
            self._navigate_to_data_page(page)
            self._wait_for_account_data(page)
        finally:
            page.remove_listener("response", capture_response)
        page.bring_to_front()
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        metrics = self._extract_captured_metrics(captured)
        for metric, selectors in self.spec.metric_selectors.items():
            value = None
            for selector in selectors:
                locator = page.locator(selector).first
                if locator.count():
                    value = parse_metric_number(locator.inner_text(timeout=2_000))
                    break
            metrics[metric] = value
        visible = self._parse_visible_metrics(page)
        visible_metrics = visible.get("metrics", {})
        if any(value is not None for value in visible_metrics.values()):
            for metric, value in visible_metrics.items():
                if metric not in metrics or metrics[metric] is None:
                    metrics[metric] = value
        if not metrics:
            evidence = self._evidence(page, "账号指标选择器尚未验收")
            raise RuntimeError(f"该平台数据页尚未用授权账号验收；证据：{evidence['screenshot_path']}")
        result = {
            "metrics": metrics,
            "identity": self._read_identity_from_page(page),
            "videos": [video for _, body in captured for video in extract_videos_from_json(body)],
            "raw_payload": {
                "source": "creator_web",
                "platform": self.platform,
                "selector_version": self.spec.selector_version,
                "validation_status": self.spec.validation_status,
                "page_url": page.url,
                "response_urls": [url for url, _ in captured],
                "collected_at": datetime.now(timezone.utc).isoformat(),
            },
        }
        if visible:
            result.update({
                "missing_metrics": visible.get("missing_metrics", []),
                "completeness": visible.get("completeness", "partial"),
            })
            result["raw_payload"].update({
                "metric_scopes": visible.get("metric_scopes", {}),
                "extra_metrics": visible.get("extra_metrics", {}),
            })
        return result

    def collect_videos(self, _: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        page.goto(self.spec.data_url, wait_until="domcontentloaded", timeout=60_000)
        page.bring_to_front()
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        if not self.spec.video_row_selectors:
            evidence = self._evidence(page, "视频列表选择器尚未验收")
            raise RuntimeError(f"该平台视频列表尚未用授权账号验收；证据：{evidence['screenshot_path']}")
        return {"videos": [], "selector_version": self.spec.selector_version, "page_url": page.url}
