import re
from datetime import datetime, timezone
from typing import Any

from .base import BasePlatformAdapter, PlatformSpec, parse_metric_number
from .kuaishou_videos import parse_kuaishou_work_list


KUAISHOU_METRIC_LABELS = ("播放量", "点赞量", "净增粉丝量", "完播率", "评论量", "分享量")


def parse_kuaishou_profile_followers(text: str) -> int | None:
    """Read the cumulative follower count from the account menu in the top bar.

    The homepage only exposes the *net new followers* card.  The actual
    follower count is displayed after opening the avatar/account-name menu,
    where Kuaishou renders it either as ``3 粉丝`` or ``粉丝 3`` depending on
    the page variant.
    """
    normalized = re.sub(r"[\t\r\n\u00a0]+", " ", text)
    number = r"([0-9][0-9,.]*(?:\.[0-9]+)?\s*[万亿]?)"
    patterns = (
        rf"{number}\s*粉丝(?:数|量)?(?=\s|$|[,，])",
        rf"(?<!净增)粉丝(?:数|量)?\s*[:：]?\s*{number}(?=\s|$|[,，])",
    )
    for pattern in patterns:
        match = re.search(pattern, normalized)
        if match and (value := parse_metric_number(match.group(1))) is not None:
            return value
    return None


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
    interaction_comment_url = "https://cp.kuaishou.com/article/comment"
    published_works_url = "https://cp.kuaishou.com/article/manage/video?status=1&from="
    spec = PlatformSpec(
        name="快手", publish_url="https://cp.kuaishou.com/article/publish/video",
        data_url="https://cp.kuaishou.com/profile", selector_version="kuaishou-2026.07-profile-menu-followers-1",
        title_selectors=("input[placeholder*='标题']", "input[placeholder*='作品标题']"),
        description_selectors=("textarea[placeholder*='描述']", "[contenteditable='true']"),
    )

    @staticmethod
    def _select_recent_comment_works(works: list[dict[str, Any]], limit: int = 15) -> list[dict[str, Any]]:
        return sorted(works, key=lambda item: int(item.get("uploadTime") or 0), reverse=True)[:limit]

    def _normalize_comment_payload(self, work: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        work_id = str(work.get("photoId") or "")
        title = str(work.get("title") or "")[:200] or None
        messages = []
        for comment in data.get("list") or []:
            comment_id = str(comment.get("commentId") or "")
            content = str(comment.get("content") or "").strip()
            if not comment_id or not content:
                continue
            parent_id = comment.get("replyToCommentId") or comment.get("replyTo")
            stamp = float(comment.get("timestamp") or 0)
            if stamp > 10_000_000_000:
                stamp /= 1000
            messages.append({
                "platform_message_id": f"kuaishou-comment-{comment_id}",
                "interaction_type": "comment_reply" if parent_id else "comment",
                "sender_name": str(comment.get("authorName") or "未知用户"),
                "sender_avatar_url": comment.get("headurl") or None,
                "content": content,
                "subject_title": title,
                "platform_url": self.interaction_comment_url,
                "occurred_at": datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                "raw_payload": {"work_id": work_id, "parent_comment_id": str(parent_id or "") or None},
            })
        return messages

    def _collect_recent_comments(self, page: Any, limit: int = 15) -> list[dict[str, Any]]:
        photo_payloads: list[dict[str, Any]] = []
        comment_template: tuple[str, dict[str, Any]] | None = None

        def capture(response: Any) -> None:
            nonlocal comment_template
            try:
                body = response.request.post_data_json
                if "/creator/comment/photoList" in response.url:
                    photo_payloads.append(response.json())
                elif "/creator/comment/commentList" in response.url and isinstance(body, dict):
                    comment_template = (response.url, body)
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.interaction_comment_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4_000)
            chooser = page.get_by_text("选择视频", exact=True).last
            if chooser.count():
                chooser.click(timeout=10_000)
                page.wait_for_timeout(3_000)
        finally:
            page.remove_listener("response", capture)
        if not photo_payloads or not comment_template:
            raise RuntimeError("快手评论页未返回作品选择列表或评论列表接口")
        works = self._select_recent_comment_works((photo_payloads[-1].get("data") or {}).get("photoList") or [], limit)
        comment_url, base_body = comment_template
        messages: list[dict[str, Any]] = []
        for work in works:
            if int(work.get("commentCount") or 0) <= 0:
                continue
            body = dict(base_body)
            body.update({"photoId": work.get("photoId"), "sortType": "", "selectedComment": False})
            response = page.evaluate(
                """async ({url, body}) => {
                    const response = await fetch(url, {
                        method: 'POST', credentials: 'same-origin',
                        headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
                    });
                    if (!response.ok) throw new Error(`请求失败 (${response.status})`);
                    return await response.json();
                }""", {"url": comment_url, "body": body},
            )
            messages.extend(self._normalize_comment_payload(work, response))
            page.wait_for_timeout(120)
        return list({item["platform_message_id"]: item for item in messages}.values())

    def collect_interactions(self, payload: dict[str, Any]) -> dict[str, Any]:
        requested = set(payload.get("types") or ())
        messages = self._collect_recent_comments(self._page(), limit=15) if requested.intersection({"comment", "comment_reply"}) else []
        return {
            "messages": messages, "read_only": True, "completeness": "complete",
            "comment_scan_complete": True, "comment_work_limit": 15,
            "private_message_scope": "unsupported",
        }

    def _read_profile_followers(self, page: Any) -> int | None:
        """Open the top-right account menu and read its lifetime follower total.

        Kuaishou uses hashed CSS class names, so the selectors deliberately
        cover the stable semantic class fragments used by its current desktop
        header.  Each click is verified by the presence of the account-menu
        action before reading any data.
        """
        try:
            account_menu = page.get_by_text("账号认证", exact=True).last
            if account_menu.count() and account_menu.is_visible(timeout=500):
                return parse_kuaishou_profile_followers(page.locator("body").inner_text(timeout=3_000))
        except Exception:
            pass

        selectors = (
            "[class*='user-info']", "[class*='userInfo']",
            "[class*='user-avatar']", "[class*='userAvatar']",
            "[class*='account-info']", "[class*='accountInfo']",
            "header [class*='avatar']", "[class*='header'] [class*='avatar']",
        )
        clicked: set[str] = set()
        for selector in selectors:
            if selector in clicked:
                continue
            clicked.add(selector)
            try:
                trigger = page.locator(selector).last
                if not trigger.count() or not trigger.is_visible(timeout=1_000):
                    continue
                trigger.click(timeout=3_000)
                page.wait_for_timeout(500)
                account_menu = page.get_by_text("账号认证", exact=True).last
                if account_menu.count() and account_menu.is_visible(timeout=1_000):
                    return parse_kuaishou_profile_followers(page.locator("body").inner_text(timeout=3_000))
            except Exception:
                continue
        return None

    def _parse_visible_metrics(self, page: Any) -> dict[str, Any]:
        visible = parse_kuaishou_home_text(page.locator("body").inner_text(timeout=5_000))
        followers = self._read_profile_followers(page)
        if followers is None:
            return visible
        visible["metrics"]["followers"] = followers
        visible["metric_scopes"]["followers"] = "lifetime"
        visible["missing_metrics"] = [key for key in visible["missing_metrics"] if key != "followers"]
        visible["completeness"] = "complete" if not visible["missing_metrics"] else "partial"
        visible["extra_metrics"]["followers_source"] = "profile_menu"
        return visible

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
