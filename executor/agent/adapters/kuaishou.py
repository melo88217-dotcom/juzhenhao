import re
from typing import Any

from .base import BasePlatformAdapter, PlatformSpec, parse_metric_number
from .kuaishou_videos import parse_kuaishou_work_list


KUAISHOU_METRIC_LABELS = ("播放量", "点赞量", "净增粉丝量", "完播率", "评论量", "分享量")


def _metric_value(text: str, label: str) -> int | None:
    match = re.search(re.escape(label), text)
    if not match:
        return None
    end = min(
        (position for item in KUAISHOU_METRIC_LABELS if item != label and (position := text.find(item, match.end())) >= 0),
        default=len(text),
    )
    block = text[match.end():end]
    block = re.sub(r"(?:昨日|较前日)\s*[+-]?\s*[\d,.万亿]+", "", block)
    return parse_metric_number(block)


def parse_kuaishou_home_text(text: str) -> dict[str, Any]:
    completion_match = re.search(r"完播率[\s\S]*?([\d.]+)\s*%", text)
    metrics = {
        "followers": None,
        "plays": _metric_value(text, "播放量"),
        "likes": _metric_value(text, "点赞量"),
        "comments": _metric_value(text, "评论量"),
        "published_count": None,
    }
    missing = [key for key, value in metrics.items() if value is None]
    return {
        "metrics": metrics,
        "metric_scopes": {
            "followers": "unavailable",
            "plays": "last_7_days",
            "likes": "last_7_days",
            "comments": "last_7_days",
            "published_count": "unavailable",
        },
        "extra_metrics": {
            "net_follower_delta": _metric_value(text, "净增粉丝量"),
            "completion_rate": float(completion_match.group(1)) if completion_match else None,
            "shares": _metric_value(text, "分享量"),
        },
        "missing_metrics": missing,
        "completeness": "complete" if not missing else "partial",
    }


class KuaishouAdapter(BasePlatformAdapter):
    published_works_url = "https://cp.kuaishou.com/article/manage/video?status=1&from="
    spec = PlatformSpec(
        name="快手", publish_url="https://cp.kuaishou.com/article/publish/video",
        data_url="https://cp.kuaishou.com/profile", selector_version="kuaishou-2026.07-published-content-2",
        title_selectors=("input[placeholder*='标题']", "input[placeholder*='作品标题']"),
        description_selectors=("textarea[placeholder*='描述']", "[contenteditable='true']"),
    )

    def _parse_visible_metrics(self, page: Any) -> dict[str, Any]:
        return parse_kuaishou_home_text(page.locator("body").inner_text(timeout=5_000))

    def _fetch_published_works(
        self,
        page: Any,
        *,
        recent_limit: int = 30,
        latest_known_video_id: str | None = None,
        target_video_id: str | None = None,
        full_published: bool = False,
    ) -> dict[str, Any]:
        responses: list[dict[str, Any]] = []

        def capture(response: Any) -> None:
            try:
                if "/rest/cp/works/v2/video/pc/photo/list" not in response.url:
                    return
                request_body = response.request.post_data_json or {}
                if str(request_body.get("queryType")) == "1":
                    responses.append(response.json())
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.published_works_url, wait_until="domcontentloaded", timeout=60_000)
            page.get_by_text("已发布", exact=True).first.wait_for(state="visible", timeout=30_000)
            page.wait_for_timeout(2_000)
            previous_count = -1
            for _ in range(25):
                merged = self._merge_work_pages(responses)
                parsed = parse_kuaishou_work_list(merged)
                ids = {item["platform_video_id"] for item in parsed["videos"]}
                enough_recent = len(parsed["videos"]) >= recent_limit
                found_known = bool(latest_known_video_id and latest_known_video_id in ids)
                found_target = bool(target_video_id and target_video_id in ids)
                if found_target or (not full_published and not target_video_id and enough_recent and (not latest_known_video_id or found_known)):
                    break
                if responses and not parsed["has_more"]:
                    break
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(1_000)
                current_count = sum(len((item.get("data") or {}).get("list") or []) for item in responses)
                if current_count == previous_count:
                    break
                previous_count = current_count
        finally:
            page.remove_listener("response", capture)
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        if not responses:
            evidence = self._evidence(page, "快手已发布作品接口未返回数据")
            raise RuntimeError(f"快手作品列表结构已变化；证据：{evidence['screenshot_path']}")
        return self._merge_work_pages(responses)

    @staticmethod
    def _merge_work_pages(responses: list[dict[str, Any]]) -> dict[str, Any]:
        unique: dict[str, dict[str, Any]] = {}
        total = 0
        for response in responses:
            data = response.get("data") or {}
            total = max(total, int(data.get("total") or 0))
            for item in data.get("list") or []:
                work_id = str(item.get("workId") or item.get("photoId") or "")
                if work_id:
                    unique[work_id] = item
        return {"data": {"list": list(unique.values()), "total": total}}

    def collect_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = super().collect_account(payload)
        page = self._page()
        work_list = self._fetch_published_works(
            page,
            recent_limit=int(payload.get("recent_video_limit") or 30),
            latest_known_video_id=payload.get("latest_known_video_id"),
            full_published=payload.get("sync_mode") == "full_published" or not payload.get("latest_known_video_id"),
        )
        parsed = parse_kuaishou_work_list(work_list)
        videos = parsed["videos"]
        latest_known_id = str(payload.get("latest_known_video_id") or "")
        if latest_known_id:
            recent_limit = int(payload.get("recent_video_limit") or 30)
            known_index = next(
                (index for index, item in enumerate(videos) if item["platform_video_id"] == latest_known_id),
                len(videos),
            )
            videos = [item for index, item in enumerate(videos) if index < known_index or index < recent_limit]
        result["videos"] = videos
        result["metrics"]["published_count"] = parsed["published_count"]
        result["raw_payload"].update({
            "source": "creator_published_works",
            "video_has_more": parsed["has_more"],
            "recent_video_limit": int(payload.get("recent_video_limit") or 30),
            "published_catalog_complete": (
                (payload.get("sync_mode") == "full_published" or not payload.get("latest_known_video_id"))
                and not parsed["has_more"]
            ),
        })
        return result

    def collect_video(self, payload: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        target_id = str(payload.get("platform_video_id") or "")
        work_list = self._fetch_published_works(page, target_video_id=target_id)
        parsed = parse_kuaishou_work_list(work_list)
        videos = [item for item in parsed["videos"] if item["platform_video_id"] == target_id]
        if not videos:
            raw_items = (work_list.get("data") or {}).get("list") or []
            raw_ids = {str(item.get("workId") or item.get("photoId") or "") for item in raw_items}
            if target_id in raw_ids or not parsed["has_more"]:
                videos = [{"platform_video_id": target_id, "is_published": False}]
            else:
                raise RuntimeError("未能完整核对该快手视频，平台作品列表可能尚未加载完成")
        return {"videos": videos, "raw_payload": {"source": "creator_published_works"}}
