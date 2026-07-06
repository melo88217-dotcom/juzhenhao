from typing import Any

from .base import BasePlatformAdapter, PlatformSpec
from .xiaohongshu_videos import parse_xiaohongshu_note_list


class XiaohongshuAdapter(BasePlatformAdapter):
    published_notes_url = "https://creator.xiaohongshu.com/new/note-manager"
    account_metric_endpoints = (
        "/api/galaxy/user/info",
        "/creator/home/personal_info",
        "/creator/datacenter/livedata/overview",
        "/creator/datacenter/account/base",
    )

    spec = PlatformSpec(
        name="小红书", publish_url="https://creator.xiaohongshu.com/publish/publish",
        data_url="https://creator.xiaohongshu.com/new/home", selector_version="xiaohongshu-2026.07-published-content-2",
        login_url="https://creator.xiaohongshu.com/login",
        title_selectors=("input[placeholder*='标题']",),
        description_selectors=("textarea[placeholder*='正文']", "[contenteditable='true']"),
    )

    def _is_account_metric_response(self, url: str) -> bool:
        return url.startswith("https://creator.xiaohongshu.com/") and any(
            endpoint in url for endpoint in self.account_metric_endpoints
        )

    @staticmethod
    def _merge_note_pages(responses: list[dict[str, Any]]) -> dict[str, Any]:
        unique: dict[str, dict[str, Any]] = {}
        next_page: int | None = None
        total = 0
        for response in responses:
            data = response.get("data") or {}
            next_page = data.get("page", next_page)
            for tag in data.get("tags") or []:
                total = max(total, int(tag.get("notes_count") or 0))
            for note in data.get("notes") or []:
                note_id = str(note.get("id") or note.get("note_id") or "")
                if note_id:
                    unique[note_id] = note
        return {"data": {"notes": list(unique.values()), "page": next_page, "total": total}}

    def _fetch_published_notes(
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
                if "/api/galaxy/v2/creator/note/user/posted?tab=1" in response.url:
                    responses.append(response.json())
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.published_notes_url, wait_until="domcontentloaded", timeout=60_000)
            published_tab = page.get_by_text("已发布", exact=True).first
            published_tab.wait_for(state="visible", timeout=30_000)
            published_tab.click()
            page.wait_for_timeout(2_000)
            stagnant_rounds = 0
            previous_response_count = -1
            for _ in range(25):
                merged = self._merge_note_pages(responses)
                parsed = parse_xiaohongshu_note_list(merged)
                public_ids = {item["platform_video_id"] for item in parsed["videos"]}
                raw_ids = {
                    str(item.get("id") or item.get("note_id") or "")
                    for item in (merged.get("data") or {}).get("notes") or []
                }
                found_target = bool(target_video_id and target_video_id in raw_ids)
                enough_recent = len(parsed["videos"]) >= recent_limit
                found_known = bool(latest_known_video_id and latest_known_video_id in public_ids)
                if found_target or (
                    not full_published
                    and not target_video_id
                    and enough_recent
                    and (not latest_known_video_id or found_known)
                ):
                    break
                if responses and not parsed["has_more"]:
                    break
                scroll = page.locator("div.content").first
                scroll.evaluate(
                    "element => { element.scrollTop = element.scrollHeight; "
                    "element.dispatchEvent(new Event('scroll')); }"
                )
                page.wait_for_timeout(1_500)
                if len(responses) == previous_response_count:
                    stagnant_rounds += 1
                    if stagnant_rounds >= 5:
                        break
                else:
                    stagnant_rounds = 0
                previous_response_count = len(responses)
        finally:
            page.remove_listener("response", capture)
        challenge = self._challenge_reason(page)
        if challenge:
            raise RuntimeError(f"需要人工处理：{challenge}")
        if not responses:
            evidence = self._evidence(page, "小红书已发布笔记接口未返回数据")
            raise RuntimeError(f"小红书笔记列表结构已变化；证据：{evidence['screenshot_path']}")
        return self._merge_note_pages(responses)

    def collect_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = super().collect_account(payload)
        page = self._page()
        full_published = payload.get("sync_mode") == "full_published" or not payload.get("latest_known_video_id")
        note_list = self._fetch_published_notes(
            page,
            recent_limit=int(payload.get("recent_video_limit") or 30),
            latest_known_video_id=payload.get("latest_known_video_id"),
            full_published=full_published,
        )
        parsed = parse_xiaohongshu_note_list(note_list)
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
            "source": "creator_published_notes",
            "video_has_more": parsed["has_more"],
            "recent_video_limit": int(payload.get("recent_video_limit") or 30),
            "published_catalog_complete": full_published and not parsed["has_more"],
        })
        return result

    def collect_video(self, payload: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        target_id = str(payload.get("platform_video_id") or "")
        note_list = self._fetch_published_notes(page, target_video_id=target_id)
        parsed = parse_xiaohongshu_note_list(note_list)
        videos = [item for item in parsed["videos"] if item["platform_video_id"] == target_id]
        if not videos:
            raw_notes = (note_list.get("data") or {}).get("notes") or []
            raw_ids = {str(item.get("id") or item.get("note_id") or "") for item in raw_notes}
            if target_id in raw_ids or not parsed["has_more"]:
                videos = [{"platform_video_id": target_id, "is_published": False}]
            else:
                raise RuntimeError("未能完整核对该小红书视频，平台作品列表可能尚未加载完成")
        return {"videos": videos, "raw_payload": {"source": "creator_published_notes"}}
