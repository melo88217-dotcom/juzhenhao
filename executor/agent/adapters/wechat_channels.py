import re
from typing import Any

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from .base import BasePlatformAdapter, PlatformSpec, parse_metric_number
from .wechat_channels_posts import parse_wechat_channels_post_pages


def _value_after_label(text: str, label: str) -> int | None:
    match = re.search(rf"{re.escape(label)}\s*([\d,.万亿]+)", text)
    return parse_metric_number(match.group(1)) if match else None


def parse_wechat_channels_home_text(text: str) -> dict[str, Any]:
    metrics = {
        "followers": _value_after_label(text, "关注者"),
        "plays": _value_after_label(text, "播放量"),
        "likes": _value_after_label(text, "点赞"),
        "comments": _value_after_label(text, "评论"),
        "published_count": _value_after_label(text, "视频"),
    }
    missing = [key for key, value in metrics.items() if value is None]
    return {
        "metrics": metrics,
        "metric_scopes": {
            "followers": "lifetime",
            "plays": "yesterday" if metrics["plays"] is not None else "unavailable",
            "likes": "yesterday" if metrics["likes"] is not None else "unavailable",
            "comments": "yesterday" if metrics["comments"] is not None else "unavailable",
            "published_count": "lifetime",
        },
        "missing_metrics": missing,
        "completeness": "complete" if not missing else "partial",
    }


class WechatChannelsAdapter(BasePlatformAdapter):
    published_video_url = "https://channels.weixin.qq.com/platform/post/list"
    published_image_url = "https://channels.weixin.qq.com/platform/post/finderNewLifePostList"
    spec = PlatformSpec(
        name="视频号", publish_url="https://channels.weixin.qq.com/platform/post/create",
        data_url="https://channels.weixin.qq.com/platform/data", selector_version="wechat_channels-2026.07-visible-profile-1",
        title_selectors=("input[placeholder*='标题']",),
        description_selectors=("textarea[placeholder*='描述']", "[contenteditable='true']"),
    )

    def _parse_visible_metrics(self, page: Any) -> dict[str, Any]:
        text = page.locator("body").first.inner_text(timeout=5_000)
        return parse_wechat_channels_home_text(text)

    def _wait_for_account_data(self, page: Any) -> None:
        ready_expression = """
            () => {
                const text = document.documentElement.innerText || '';
                return (text.includes('视频号ID') && text.includes('关注者'))
                    || text.includes('扫码登录');
            }
        """
        for attempt in range(2):
            try:
                page.wait_for_function(ready_expression, timeout=20_000)
                return
            except PlaywrightTimeoutError:
                if attempt == 0:
                    page.reload(wait_until="domcontentloaded", timeout=60_000)
                    continue
                evidence = self._evidence(page, "视频号数据页刷新重试后仍未渲染")
                raise RuntimeError(
                    f"视频号数据页加载超时，已自动刷新重试；证据：{evidence['screenshot_path']}"
                )

    def _wait_for_post_list_response(
        self,
        page: Any,
        captured: list[tuple[str, dict[str, Any], dict[str, Any]]],
    ) -> None:
        for attempt in range(2):
            for _ in range(20):
                if captured:
                    return
                page.wait_for_timeout(1_000)
            if captured:
                return
            if attempt == 0:
                page.reload(wait_until="domcontentloaded", timeout=60_000)

    def _fetch_published_posts(
        self,
        page: Any,
        *,
        full_published: bool = False,
        recent_limit: int = 30,
        latest_known_video_id: str | None = None,
        target_video_id: str | None = None,
    ) -> dict[str, Any]:
        pages: list[dict[str, Any]] = []
        fetched_pages = 0
        all_complete = True

        for route in (self.published_video_url, self.published_image_url):
            captured: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

            def capture(response: Any) -> None:
                if "/post/post_list" not in response.url:
                    return
                try:
                    request_body = response.request.post_data_json
                    body = response.json()
                    if isinstance(request_body, dict) and isinstance(body, dict):
                        captured.append((response.url, request_body, body))
                except Exception:
                    return

            page.on("response", capture)
            try:
                page.goto(route, wait_until="domcontentloaded", timeout=60_000)
                self._wait_for_post_list_response(page, captured)
            finally:
                page.remove_listener("response", capture)
            challenge = self._challenge_reason(page)
            if challenge:
                raise RuntimeError(f"需要人工处理：{challenge}")
            if not captured:
                evidence = self._evidence(page, "视频号已发表作品接口未返回数据")
                raise RuntimeError(f"视频号内容管理页未返回作品列表；证据：{evidence['screenshot_path']}")

            request_url, request_body, first_page = captured[-1]
            route_pages = [first_page]
            fetched_pages += 1
            data = first_page.get("data") if isinstance(first_page.get("data"), dict) else {}
            total = int(data.get("totalCount") or 0)
            page_size = int(request_body.get("pageSize") or 10)
            current_page = int(request_body.get("currentPage") or 1)

            while len([item for body in route_pages for item in (body.get("data") or {}).get("list", [])]) < total:
                parsed = parse_wechat_channels_post_pages(route_pages)
                ids = {item["platform_video_id"] for item in parsed["videos"]}
                enough_recent = len(parsed["videos"]) >= recent_limit
                found_known = bool(latest_known_video_id and latest_known_video_id in ids)
                found_target = bool(target_video_id and target_video_id in ids)
                if target_video_id and found_target:
                    all_complete = False
                    break
                if not full_published and not target_video_id and enough_recent and (
                    not latest_known_video_id or found_known
                ):
                    all_complete = False
                    break
                current_page += 1
                next_body = dict(request_body)
                next_body.update({"currentPage": current_page, "pageSize": page_size})
                next_page = page.evaluate(
                    """async ({ url, body }) => {
                        const response = await fetch(url, {
                            method: 'POST', credentials: 'same-origin',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify(body),
                        });
                        if (!response.ok) throw new Error(`作品列表请求失败 (${response.status})`);
                        return await response.json();
                    }""",
                    {"url": request_url, "body": next_body},
                )
                if not isinstance(next_page, dict):
                    all_complete = False
                    break
                route_pages.append(next_page)
                fetched_pages += 1
                next_data = next_page.get("data") if isinstance(next_page.get("data"), dict) else {}
                if not next_data.get("list"):
                    break
                if fetched_pages >= 50:
                    all_complete = False
                    break
            pages.extend(route_pages)

        return {"pages": pages, "catalog_complete": all_complete, "fetched_pages": fetched_pages}

    def collect_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = super().collect_account(payload)
        page = self._page()
        latest_known_id = str(payload.get("latest_known_video_id") or "")
        full_published = payload.get("sync_mode") == "full_published" or not latest_known_id
        fetched = self._fetch_published_posts(
            page,
            full_published=full_published,
            recent_limit=int(payload.get("recent_video_limit") or 30),
            latest_known_video_id=latest_known_id or None,
        )
        parsed = parse_wechat_channels_post_pages(fetched["pages"])
        videos = parsed["videos"]
        if latest_known_id and not full_published:
            known_index = next(
                (index for index, item in enumerate(videos) if item["platform_video_id"] == latest_known_id),
                len(videos),
            )
            recent_limit = int(payload.get("recent_video_limit") or 30)
            videos = [item for index, item in enumerate(videos) if index < known_index or index < recent_limit]
        result["videos"] = videos
        if full_published and fetched["catalog_complete"]:
            result["metrics"]["published_count"] = parsed["published_count"]
        result["raw_payload"].update({
            "source": "creator_published_works",
            "recent_video_limit": int(payload.get("recent_video_limit") or 30),
            "video_pages": fetched["fetched_pages"],
            "published_catalog_complete": bool(fetched["catalog_complete"] and full_published),
            "includes_content_types": ["video", "image"],
        })
        return result

    def collect_video(self, payload: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        target_id = str(payload.get("platform_video_id") or "")
        fetched = self._fetch_published_posts(page, target_video_id=target_id)
        parsed = parse_wechat_channels_post_pages(fetched["pages"])
        videos = [item for item in parsed["videos"] if item["platform_video_id"] == target_id]
        if not videos:
            if fetched["catalog_complete"]:
                videos = [{"platform_video_id": target_id, "is_published": False}]
            else:
                raise RuntimeError("未能完整核对视频号已发表作品，暂不修改该作品状态")
        return {
            "videos": videos,
            "raw_payload": {
                "source": "creator_published_works",
                "video_pages": fetched["fetched_pages"],
                "published_catalog_complete": fetched["catalog_complete"],
            },
        }
