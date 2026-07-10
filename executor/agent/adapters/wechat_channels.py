import re
from datetime import datetime, timezone
from hashlib import sha256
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
    interaction_comment_url = "https://channels.weixin.qq.com/platform/interaction/comment"
    interaction_private_url = "https://channels.weixin.qq.com/platform/private_msg"
    published_video_url = "https://channels.weixin.qq.com/platform/post/list"
    published_image_url = "https://channels.weixin.qq.com/platform/post/finderNewLifePostList"
    spec = PlatformSpec(
        name="视频号", publish_url="https://channels.weixin.qq.com/platform/post/create",
        data_url="https://channels.weixin.qq.com/platform/data", selector_version="wechat_channels-2026.07-visible-profile-1",
        title_selectors=("input[placeholder*='标题']",),
        description_selectors=("textarea[placeholder*='描述']", "[contenteditable='true']"),
    )

    @staticmethod
    def _select_recent_comment_posts(
        video_posts: list[dict[str, Any]], image_posts: list[dict[str, Any]], limit: int = 30,
    ) -> dict[str, list[dict[str, Any]]]:
        newest = lambda items: sorted(items, key=lambda item: int(item.get("createTime") or 0), reverse=True)[:limit]
        return {"video": newest(video_posts), "image": newest(image_posts)}

    @staticmethod
    def _iso_time(value: Any) -> str:
        stamp = float(value or 0)
        if stamp > 10_000_000_000:
            stamp /= 1000
        return datetime.fromtimestamp(stamp, timezone.utc).isoformat()

    def _normalize_comment_payload(self, post: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        comments = data.get("comment") or data.get("commentList") or []
        desc = post.get("desc") if isinstance(post.get("desc"), dict) else {}
        title = str(desc.get("description") or post.get("title") or "")[:200] or None
        work_id = str(post.get("objectId") or post.get("exportId") or "")
        messages = []
        for comment in comments:
            comment_id = str(comment.get("commentId") or comment.get("id") or comment.get("comment_id") or "")
            content = str(comment.get("content") or comment.get("commentContent") or comment.get("text") or "").strip()
            if not comment_id or not content:
                continue
            parent_id = comment.get("replyCommentId") or comment.get("parentCommentId") or comment.get("replyToCommentId")
            messages.append({
                "platform_message_id": f"wechat-channels-comment-{comment_id}",
                "interaction_type": "comment_reply" if parent_id else "comment",
                "sender_name": str(comment.get("commentNickname") or comment.get("nickname") or comment.get("nickName") or comment.get("username") or "未知用户"),
                "sender_avatar_url": comment.get("commentHeadurl") or comment.get("headImgUrl") or comment.get("avatarUrl"),
                "content": content,
                "subject_title": title,
                "platform_url": self.interaction_comment_url,
                "occurred_at": self._iso_time(comment.get("commentCreatetime") or comment.get("createTime") or comment.get("timestamp")),
                "raw_payload": {"work_id": work_id, "parent_comment_id": str(parent_id or "") or None},
            })
        return messages

    def _normalize_greeting_messages(
        self, history: dict[str, Any], sessions: dict[str, Any],
    ) -> list[dict[str, Any]]:
        history_data = history.get("data") if isinstance(history.get("data"), dict) else history
        session_data = sessions.get("data") if isinstance(sessions.get("data"), dict) else sessions
        session_map = {
            str(item.get("sessionId") or ""): item
            for item in (session_data.get("sessionInfo") or [])
        }
        messages = []
        for message in history_data.get("msg") or []:
            session_id = str(message.get("sessionId") or message.get("session_id") or "")
            session = session_map.get(session_id, {})
            message_id = str(message.get("msgId") or message.get("messageId") or message.get("id") or "")
            content = message.get("content") or message.get("text") or message.get("msgContent")
            if isinstance(content, dict):
                content = content.get("text") or content.get("content")
            content = str(content or "").strip()
            if not content:
                continue
            if not message_id:
                message_id = sha256(f"{session_id}|{content}|{message.get('createTime')}".encode()).hexdigest()
            messages.append({
                "platform_message_id": f"wechat-channels-message-{message_id}",
                "interaction_type": "direct_message",
                "sender_name": str(session.get("nickname") or message.get("nickname") or "未知用户"),
                "sender_avatar_url": session.get("headImgUrl") or message.get("headImgUrl"),
                "content": content,
                "subject_title": None,
                "platform_url": self.interaction_private_url,
                "occurred_at": self._iso_time(message.get("createTime") or message.get("timestamp")),
                "raw_payload": {"session_id": session_id, "source": "greeting_messages"},
            })
        return messages

    def _parse_visible_greetings(self, page: Any) -> list[dict[str, Any]]:
        rows = page.locator("body").last.locator("li, [class*='session'], [class*='message-item']").evaluate_all(
            """rows => rows.map(row => ({
                text: (row.innerText || '').trim(),
                avatar: row.querySelector('img')?.getAttribute('src') || '',
            })).filter(row => row.text && row.text.length < 500)"""
        )
        now = datetime.now(timezone.utc).isoformat()
        messages = []
        for row in rows:
            lines = [line.strip() for line in str(row.get("text") or "").splitlines() if line.strip()]
            if len(lines) < 2 or any(label in lines[0] for label in ("全部消息", "打招呼消息")):
                continue
            sender, content = lines[0], lines[-1]
            digest = sha256(f"{sender}|{content}|{'|'.join(lines)}".encode("utf-8")).hexdigest()
            messages.append({
                "platform_message_id": f"wechat-channels-dom-{digest}",
                "interaction_type": "direct_message", "sender_name": sender,
                "sender_avatar_url": row.get("avatar") or None, "content": content,
                "subject_title": None, "platform_url": self.interaction_private_url,
                "occurred_at": now, "raw_payload": {"source": "visible_greeting_list", "row": lines},
            })
        return messages

    @staticmethod
    def _request_json(page: Any, url: str, body: dict[str, Any]) -> dict[str, Any]:
        return page.evaluate(
            """async ({url, body}) => {
                const response = await fetch(url, {
                    method: 'POST', credentials: 'same-origin',
                    headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
                });
                if (!response.ok) throw new Error(`请求失败 (${response.status})`);
                return await response.json();
            }""", {"url": url, "body": body},
        )

    def _collect_recent_comments(self, page: Any, limit: int = 30) -> list[dict[str, Any]]:
        post_templates: dict[int, tuple[str, dict[str, Any], dict[str, Any]]] = {}
        comment_template: tuple[str, dict[str, Any]] | None = None

        def capture(response: Any) -> None:
            nonlocal comment_template
            try:
                url = response.url
                body = response.request.post_data_json
                if not isinstance(body, dict):
                    return
                if "/post/post_list" in url:
                    post_templates[int(body.get("userpageType") or 0)] = (url, body, response.json())
                elif "/comment/comment_list" in url:
                    comment_template = (url, body)
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.interaction_comment_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(5_000)
            image_tab = page.get_by_text("图文", exact=True).last
            if image_tab.count():
                image_tab.click(timeout=10_000)
                page.wait_for_timeout(3_000)
        finally:
            page.remove_listener("response", capture)
        if 13 not in post_templates or 12 not in post_templates:
            raise RuntimeError("视频号评论页未同时返回视频和图文作品列表")

        categorized: dict[str, list[dict[str, Any]]] = {"video": [], "image": []}
        for category, page_type in (("video", 13), ("image", 12)):
            url, template, first = post_templates[page_type]
            response = first
            last_buff = ""
            for page_no in range(10):
                data = response.get("data") or {}
                categorized[category].extend(data.get("list") or [])
                last_buff = str(data.get("lastBuff") or "")
                if len(categorized[category]) >= limit or not data.get("continueFlag") or not last_buff:
                    break
                next_body = dict(template)
                next_body["lastBuff"] = last_buff
                response = self._request_json(page, url, next_body)
                page.wait_for_timeout(120)

        selected = self._select_recent_comment_posts(categorized["video"], categorized["image"], limit)
        messages: list[dict[str, Any]] = []
        for posts in selected.values():
            for post in posts:
                inline = {"data": {"comment": post.get("commentList") or []}}
                messages.extend(self._normalize_comment_payload(post, inline))
                if int(post.get("commentCount") or 0) <= len(post.get("commentList") or []):
                    continue
                if not comment_template:
                    raise RuntimeError("视频号评论列表接口未加载，无法完整读取作品评论")
                comment_url, base_body = comment_template
                last_buff = ""
                for _ in range(20):
                    body = dict(base_body)
                    body.update({"exportId": post.get("objectId") or post.get("exportId"), "lastBuff": last_buff})
                    response = self._request_json(page, comment_url, body)
                    messages.extend(self._normalize_comment_payload(post, response))
                    data = response.get("data") or {}
                    last_buff = str(data.get("lastBuff") or "")
                    if not data.get("downContinueFlag") or not last_buff:
                        break
                    page.wait_for_timeout(120)
        return list({item["platform_message_id"]: item for item in messages}.values())

    def _collect_greeting_messages(self, page: Any) -> list[dict[str, Any]]:
        histories: list[dict[str, Any]] = []
        sessions: list[dict[str, Any]] = []

        def capture(response: Any) -> None:
            try:
                if "/private-msg/get-history-msg" in response.url:
                    histories.append(response.json())
                elif "/private-msg/get-session-info" in response.url:
                    sessions.append(response.json())
            except Exception:
                return

        page.on("response", capture)
        try:
            page.goto(self.interaction_private_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4_000)
            greeting_tab = page.get_by_text("打招呼消息", exact=True).last
            if greeting_tab.count():
                greeting_tab.click(timeout=10_000)
                page.wait_for_timeout(3_000)
            visible = self._parse_visible_greetings(page)
        finally:
            page.remove_listener("response", capture)
        session_payload = {"data": {"sessionInfo": [
            item for payload in sessions for item in ((payload.get("data") or {}).get("sessionInfo") or [])
        ]}}
        messages = list(visible)
        for history in histories:
            messages.extend(self._normalize_greeting_messages(history, session_payload))
        return list({item["platform_message_id"]: item for item in messages}.values())

    def collect_interactions(self, payload: dict[str, Any]) -> dict[str, Any]:
        page = self._page()
        requested = set(payload.get("types") or ())
        messages: list[dict[str, Any]] = []
        if requested.intersection({"comment", "comment_reply"}):
            messages.extend(self._collect_recent_comments(page, limit=30))
        if "direct_message" in requested:
            messages.extend(self._collect_greeting_messages(page))
        return {
            "messages": list({item["platform_message_id"]: item for item in messages}.values()),
            "read_only": True, "completeness": "complete", "comment_scan_complete": True,
            "comment_work_limit": {"video": 30, "image": 30}, "private_message_scope": "greeting_messages",
        }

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
