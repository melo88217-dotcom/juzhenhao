from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from typing import Any
from urllib.parse import urlencode

from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from .base import BasePlatformAdapter, PlatformSpec
XIAOHONGSHU_WEB_URL = "https://www.xiaohongshu.com/"
XIAOHONGSHU_MESSAGES_URL = (
    "https://www.xiaohongshu.com/chat?channel_id=&channel_type=message_pc_page"
)
XIAOHONGSHU_LOGIN_MARKERS = ("登录后查看消息", "手机号登录", "小红书扫码登录")


def _first(item: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((item[key] for key in keys if item.get(key) not in (None, "")), None)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        nested = _first(value, ("text", "content", "value"))
        return _text(nested)
    return ""


def _iso_time(value: Any, *, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone(timedelta(hours=8)))
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        stamp = float(value)
        stamp = stamp / 1000 if stamp > 10_000_000_000 else stamp
        return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()
    text = str(value or "").strip()
    if not text:
        return current.isoformat()
    for pattern in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            parsed = datetime.strptime(text.replace("Z", "+0000"), pattern)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=current.tzinfo)
            return parsed.isoformat()
        except ValueError:
            continue
    try:
        month_day_match = re.fullmatch(r"(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2}))?", text)
        if month_day_match:
            month, day, hour, minute = month_day_match.groups()
            return current.replace(
                month=int(month),
                day=int(day),
                hour=int(hour or 0),
                minute=int(minute or 0),
                second=0,
                microsecond=0,
            ).isoformat()
        relative_match = re.search(r"(\d{1,2}):(\d{2})", text)
        if relative_match:
            hour, minute = (int(part) for part in relative_match.groups())
            day = current
            if text.startswith("昨天"):
                day -= timedelta(days=1)
            elif text.startswith("前天"):
                day -= timedelta(days=2)
            else:
                weekday_names = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
                weekday = next((index for index, name in enumerate(weekday_names) if text.startswith(name)), None)
                if weekday is not None:
                    day -= timedelta(days=(current.weekday() - weekday) % 7)
            return day.replace(hour=hour, minute=minute, second=0, microsecond=0).isoformat()
    except (TypeError, ValueError):
        pass
    return current.isoformat()


def xiaohongshu_login_required(page_url: str, body_text: str) -> bool:
    return "/login" in page_url.lower() or any(marker in body_text for marker in XIAOHONGSHU_LOGIN_MARKERS)


def _sender_details(item: dict[str, Any]) -> tuple[str, str | None]:
    sender = _text(_first(item, (
        "sender_name", "senderName", "nickname", "nickName", "user_name", "username", "name",
    )))
    avatar = _first(item, ("avatar", "avatar_url", "avatarUrl", "image"))
    for key in ("sender", "from_user", "fromUser", "user", "user_info", "userInfo", "target_user", "targetUser"):
        nested = item.get(key)
        if not isinstance(nested, dict):
            continue
        sender = sender or _text(_first(nested, (
            "nickname", "nickName", "name", "user_name", "username", "sender_name", "senderName",
        )))
        avatar = avatar or _first(nested, ("avatar", "avatar_url", "avatarUrl", "image"))
    return sender or "未知用户", str(avatar) if avatar else None


def normalize_xiaohongshu_chat_payload(payload: Any) -> list[dict[str, Any]]:
    """Normalize one latest message per chat session without walking message history."""
    messages: dict[str, dict[str, Any]] = {}

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            is_notification = all(key in value for key in ("msg_id", "msg_content", "msg_time")) and any(
                key in value for key in ("unread", "show_alert", "visible")
            )
            if is_notification:
                content = _text(value.get("msg_content"))
                if content:
                    raw_id = str(value["msg_id"])
                    platform_message_id = f"xiaohongshu-message-{raw_id}"
                    messages.setdefault(platform_message_id, {
                        "platform_message_id": platform_message_id,
                        "interaction_type": "direct_message",
                        "sender_name": "小红书新消息",
                        "sender_avatar_url": None,
                        "content": content,
                        "subject_title": None,
                        "platform_url": XIAOHONGSHU_MESSAGES_URL,
                        "occurred_at": _iso_time(value.get("msg_time")),
                        "raw_payload": value,
                    })
            message = next((
                value[key] for key in (
                    "last_message", "lastMessage", "last_msg", "lastMsg", "latest_message", "latestMessage",
                )
                if isinstance(value.get(key), dict)
            ), None)
            channel_id = _first(value, (
                "channel_id", "channelId", "session_id", "sessionId", "conversation_id", "conversationId", "chat_id", "chatId",
            ))
            flattened_session = channel_id and any(key in value for key in (
                "last_content", "lastContent", "last_message", "lastMessage", "last_msg", "lastMsg",
                "latest_message", "latestMessage", "unread_count", "unreadCount",
            ))
            if not message and flattened_session:
                message = value
            if message is None or not channel_id:
                for child in value.values():
                    visit(child)
                return
            merged = {**value, **message}
            content = _text(_first(merged, (
                "content", "text", "message", "msg_content", "msgContent", "last_content", "lastContent",
            )))
            raw_id = _first(merged, (
                "message_id", "messageId", "msg_id", "msgId", "chat_message_id", "chatMessageId",
            ))
            outgoing = _first(merged, ("is_self", "isSelf", "from_self", "fromSelf", "sent_by_me", "sentByMe"))
            direction = str(_first(merged, ("direction", "message_direction", "messageDirection")) or "").lower()
            if content and outgoing is not True and direction not in {"outgoing", "send", "sent"}:
                sender_name, avatar = _sender_details(merged)
                occurred_at = _iso_time(_first(merged, (
                    "create_time", "createTime", "created_at", "createdAt", "timestamp", "send_time", "sendTime", "time",
                )))
                stable_source = str(raw_id or sha256(
                    f"{channel_id}|{sender_name}|{content}|{occurred_at}".encode("utf-8")
                ).hexdigest())
                platform_message_id = f"xiaohongshu-message-{stable_source}"
                query = urlencode({"channel_id": channel_id, "channel_type": "message_pc_page"}) if channel_id else ""
                messages.setdefault(platform_message_id, {
                    "platform_message_id": platform_message_id,
                    "interaction_type": "direct_message",
                    "sender_name": sender_name,
                    "sender_avatar_url": avatar,
                    "content": content,
                    "subject_title": None,
                    "platform_url": f"https://www.xiaohongshu.com/chat?{query}" if query else XIAOHONGSHU_MESSAGES_URL,
                    "occurred_at": occurred_at,
                    "raw_payload": value,
                })
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    return list(messages.values())


def normalize_xiaohongshu_chat_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize the visible conversation list when the chat API is unavailable or changes."""
    messages: dict[str, dict[str, Any]] = {}
    for row in rows:
        sender = _text(row.get("sender")) or "未知用户"
        content = _text(row.get("content"))
        unread_count = _text(row.get("unread_count"))
        if unread_count and content.endswith(f" {unread_count}"):
            content = content[:-(len(unread_count) + 1)].rstrip()
        if not content:
            continue
        # The navigation unread badge can look like a conversation row
        # (for example sender "1", content "消息"). It is not a private message.
        if sender.isdigit() and content in {"消息", "通知", "私信"}:
            continue
        href = _text(row.get("href"))
        channel_id = _text(row.get("channel_id"))
        stable_source = sha256(f"{channel_id}|{sender}|{content}".encode("utf-8")).hexdigest()
        platform_message_id = f"xiaohongshu-dom-{stable_source}"
        messages[platform_message_id] = {
            "platform_message_id": platform_message_id,
            "interaction_type": "direct_message",
            "sender_name": sender,
            "sender_avatar_url": row.get("avatar"),
            "content": content,
            "subject_title": None,
            "platform_url": href or XIAOHONGSHU_MESSAGES_URL,
            "occurred_at": _iso_time(row.get("time")),
            "raw_payload": {"source": "visible_chat_row", "channel_id": channel_id},
        }
    return list(messages.values())


def xiaohongshu_conversation_marker(row: dict[str, Any]) -> str:
    source = "|".join(
        _text(row.get(key))
        for key in ("conversation_id", "sender", "content", "time", "unread_count")
    )
    return f"xiaohongshu-conversation-{sha256(source.encode('utf-8')).hexdigest()}"


def normalize_xiaohongshu_chat_history(
    rows: list[dict[str, Any]],
    conversation: dict[str, Any],
) -> list[dict[str, Any]]:
    """Normalize every currently loaded inbound message from one conversation."""
    messages: dict[str, dict[str, Any]] = {}
    conversation_id = _text(conversation.get("conversation_id"))
    sender = _text(conversation.get("sender")) or "未知用户"
    avatar = conversation.get("avatar")
    for row in rows:
        if bool(row.get("outgoing")):
            continue
        content = _text(row.get("content"))
        if not content:
            content_type = _text(row.get("content_type"))
            content = {
                "2": "[图片消息]",
                "3": "[视频消息]",
                "4": "[分享消息]",
            }.get(content_type, "[非文本消息]")
        raw_id = _text(row.get("message_id"))
        occurred_at = _iso_time(row.get("time"))
        stable_source = raw_id or sha256(
            f"{conversation_id}|{row.get('store_id')}|{content}|{occurred_at}".encode("utf-8")
        ).hexdigest()
        platform_message_id = f"xiaohongshu-message-{stable_source}"
        messages[platform_message_id] = {
            "platform_message_id": platform_message_id,
            "interaction_type": "direct_message",
            "sender_name": sender,
            "sender_avatar_url": avatar,
            "content": content,
            "subject_title": None,
            "platform_url": f"https://www.xiaohongshu.com/chat/{conversation_id}",
            "occurred_at": occurred_at,
            "raw_payload": {
                "source": "xiaohongshu_web_conversation",
                "conversation_id": conversation_id,
                "message_id": raw_id or None,
                "store_id": row.get("store_id"),
                "content_type": row.get("content_type"),
            },
        }
    return list(messages.values())


def merge_xiaohongshu_chat_messages(
    captured_messages: list[dict[str, Any]],
    visible_messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Prefer sender-aware visible conversations; use the generic web alert only as fallback."""
    source = visible_messages or captured_messages
    return list({item["platform_message_id"]: item for item in source}.values())


class XiaohongshuAdapter(BasePlatformAdapter):
    messages_url = XIAOHONGSHU_MESSAGES_URL

    spec = PlatformSpec(
        name="小红书", publish_url=XIAOHONGSHU_WEB_URL,
        data_url=XIAOHONGSHU_WEB_URL, selector_version="xiaohongshu-2026.09-web-interactions-only",
        login_url=XIAOHONGSHU_WEB_URL,
        title_selectors=("input[placeholder*='标题']",),
        description_selectors=("textarea[placeholder*='正文']", "[contenteditable='true']"),
    )

    @staticmethod
    def _parse_visible_chat_rows(page: Any) -> list[dict[str, Any]]:
        script = """
            () => {
                const explicitCandidates = Array.from(document.querySelectorAll('.xhs-im-conv-item'));
                const fallbackCandidates = explicitCandidates.length ? [] : Array.from(document.querySelectorAll(
                    "[class*='conversation-item'], [class*='session-item']"
                ));
                const candidates = Array.from(new Set([...explicitCandidates, ...fallbackCandidates]));
                return candidates.map((element) => {
                    const lines = (element.innerText || '').split(/\\n+/).map((line) => line.trim()).filter(Boolean);
                    const link = element.matches('a') ? element : element.querySelector("a[href*='/chat']");
                    const href = link ? link.href : '';
                    let conversationId = element.dataset.convId || '';
                    try {
                        const url = new URL(href);
                        conversationId = conversationId || url.searchParams.get('channel_id') || url.pathname.split('/').pop() || '';
                    } catch (_) {}
                    const sender = element.querySelector('.xhs-im-conv-item__name')?.textContent?.trim() || lines[0] || '';
                    const content = element.querySelector('.xhs-im-conv-item__summary-text')?.textContent?.trim() || '';
                    const time = element.querySelector('.xhs-im-conv-item__time')?.textContent?.trim() || '';
                    const unreadCount = element.querySelector(
                        ".xhs-im-conv-item__unread, [class*='unread-count'], [class*='badge']"
                    )?.textContent?.trim() || '';
                    return {
                        conversation_id: conversationId,
                        sender,
                        content: content || lines.filter((line) => line !== sender && line !== time).join(' '),
                        time,
                        href: href || (conversationId ? `https://www.xiaohongshu.com/chat/${conversationId}` : ''),
                        channel_id: conversationId,
                        unread_count: unreadCount,
                        avatar: element.querySelector('.xhs-im-conv-item__avatar, img')?.src || null,
                    };
                }).filter((row) => row.conversation_id && row.sender && row.sender !== '消息');
            }
        """
        try:
            return page.locator("body").first.evaluate(script)
        except (AttributeError, PlaywrightTimeoutError, PlaywrightError):
            return []

    @classmethod
    def _load_conversation_rows(cls, page: Any) -> tuple[list[dict[str, Any]], bool]:
        scroll = page.locator(".xhs-im-conv-list__scroll").first
        try:
            scroll.wait_for(state="visible", timeout=10_000)
        except (AttributeError, PlaywrightTimeoutError, PlaywrightError):
            return cls._parse_visible_chat_rows(page), False
        conversations: dict[str, dict[str, Any]] = {}
        unchanged_rounds = 0
        for _ in range(40):
            before = len(conversations)
            for row in cls._parse_visible_chat_rows(page):
                conversations[_text(row.get("conversation_id"))] = row
            metrics = scroll.evaluate(
                "element => ({top: element.scrollTop, height: element.clientHeight, total: element.scrollHeight})"
            )
            at_end = metrics["top"] + metrics["height"] >= metrics["total"] - 2
            if at_end:
                return list(conversations.values()), True
            scroll.evaluate("element => { element.scrollTop = element.scrollHeight; }")
            page.wait_for_timeout(350)
            unchanged_rounds = unchanged_rounds + 1 if len(conversations) == before else 0
            if unchanged_rounds >= 3:
                break
        return list(conversations.values()), False

    @staticmethod
    def _parse_visible_chat_history(page: Any) -> list[dict[str, Any]]:
        script = """
            () => {
                const root = document.querySelector('.xhs-im-msg-list');
                if (!root) return [];
                let currentTime = '';
                const messages = [];
                for (const element of root.children) {
                    if (element.classList.contains('xhs-im-msg-list__time-divider')) {
                        currentTime = (element.textContent || '').trim();
                        continue;
                    }
                    if (!element.classList.contains('chat-item')) continue;
                    const outgoing = Boolean(element.querySelector(
                        '.chat-item__content--right, .chat-item__bubble--self, .chat-item__bubble-row--right'
                    ));
                    const text = element.querySelector('.xhs-im-bubble__text')?.textContent?.trim()
                        || element.querySelector('.chat-item__bubble')?.innerText?.trim()
                        || '';
                    messages.push({
                        message_id: element.dataset.messageId || '',
                        store_id: element.dataset.storeId || '',
                        content_type: element.dataset.contentType || '',
                        content: text,
                        time: currentTime,
                        outgoing,
                    });
                }
                return messages;
            }
        """
        try:
            return page.locator("body").first.evaluate(script)
        except (AttributeError, PlaywrightTimeoutError, PlaywrightError):
            return []

    def collect_interactions(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Read new Xiaohongshu web messages by opening changed conversations."""
        requested = set(payload.get("types") or ())
        if "direct_message" not in requested:
            return {
                "messages": [], "read_only": True, "completeness": "complete",
                "comment_scan_complete": False,
                "direct_message_scan_complete": False,
                "comment_collection_disabled": True,
                "private_message_scope": "xiaohongshu_web_chat",
            }
        page = self._page()
        captured: list[tuple[str, Any]] = []
        known_cursors = payload.get("conversation_cursors")
        if not isinstance(known_cursors, dict):
            known_cursors = {}
        baseline_established = bool(
            payload.get("direct_message_baseline_established")
            and payload.get("conversation_cursor_baseline_established")
        )

        def capture(response: Any) -> None:
            try:
                url = response.url.lower()
                content_type = response.headers.get("content-type", "").lower()
                if "json" in content_type and any(
                    marker in url for marker in ("message", "chat", "conversation", "session", "/im/", "/msg/")
                ):
                    captured.append((response.url, response.json()))
            except Exception:
                return

        page.on("response", capture)
        messages: dict[str, dict[str, Any]] = {}
        cursor_updates: list[dict[str, Any]] = []
        failed_conversations: list[str] = []
        scanned_conversations = 0
        skipped_conversations = 0
        visible_rows: list[dict[str, Any]] = []
        conversation_list_complete = False
        try:
            page.goto(self.messages_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(3_000)
            current_url = str(getattr(page, "url", ""))
            body_text = page.locator("body").first.inner_text(timeout=5_000)
            if xiaohongshu_login_required(current_url, body_text):
                raise RuntimeError("需要人工处理：请先登录小红书网页版")
            challenge = self._challenge_reason(page)
            if challenge:
                raise RuntimeError(f"需要人工处理：{challenge}")
            chat_ready = "/chat" in current_url.lower()
            visible_rows, conversation_list_complete = self._load_conversation_rows(page)
            for conversation in visible_rows:
                conversation_id = _text(conversation.get("conversation_id"))
                marker = xiaohongshu_conversation_marker(conversation)
                previous = known_cursors.get(conversation_id)
                if isinstance(previous, dict) and previous.get("latest_marker") == marker:
                    skipped_conversations += 1
                    continue
                if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", conversation_id):
                    failed_conversations.append(conversation_id or "unknown")
                    continue
                try:
                    page.goto(
                        f"https://www.xiaohongshu.com/chat/{conversation_id}",
                        wait_until="domcontentloaded",
                        timeout=60_000,
                    )
                    page.locator(".xhs-im-msg-list").first.wait_for(state="visible", timeout=10_000)
                    page.wait_for_timeout(500)
                    history = self._parse_visible_chat_history(page)
                    if conversation.get("content") and not history:
                        raise RuntimeError("会话已打开但未读取到消息气泡")
                    for message in normalize_xiaohongshu_chat_history(history, conversation):
                        messages[message["platform_message_id"]] = message
                    latest_message_id = next(
                        (_text(item.get("message_id")) for item in reversed(history) if item.get("message_id")),
                        "",
                    )
                    cursor_updates.append({
                        "conversation_id": conversation_id,
                        "latest_marker": marker,
                        "latest_message_id": latest_message_id or None,
                    })
                    scanned_conversations += 1
                except (PlaywrightTimeoutError, PlaywrightError, RuntimeError):
                    failed_conversations.append(conversation_id)
        finally:
            page.remove_listener("response", capture)

        scan_complete = chat_ready and conversation_list_complete and not failed_conversations
        if not scan_complete and not baseline_established:
            messages.clear()
            cursor_updates.clear()
        missing_reason = None
        if not chat_ready:
            missing_reason = "未进入小红书网页版消息页，请检查登录状态或页面结构"
        elif not conversation_list_complete:
            missing_reason = "小红书会话列表未完整加载，本轮未推进未完成会话游标"
        elif failed_conversations:
            missing_reason = f"{len(failed_conversations)} 个小红书会话读取失败，将在下轮重试"
        return {
            "messages": list(messages.values()),
            "captured_responses": len(captured),
            "visible_conversations": len(visible_rows),
            "scanned_conversations": scanned_conversations,
            "skipped_unchanged_conversations": skipped_conversations,
            "failed_conversations": failed_conversations,
            "conversation_cursors": cursor_updates,
            "read_only": True,
            "completeness": "complete" if scan_complete else "partial",
            "missing_reason": missing_reason,
            "comment_scan_complete": False,
            "comment_collection_disabled": True,
            "direct_message_scan_complete": scan_complete,
            "private_message_scope": "xiaohongshu_web_chat",
        }

    def collect_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("账号指标和视频数据监控已关闭，小红书当前仅检查网页版私信")

    def collect_video(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("视频数据监控已关闭，小红书当前仅检查网页版私信")
