from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any


ID_KEYS = ("message_id", "msg_id", "comment_id", "reply_id", "id")
CONTENT_KEYS = ("content", "text", "message", "comment_text", "reply_text")
SENDER_KEYS = ("nickname", "user_name", "username", "sender_name", "author_name")
TIME_KEYS = ("create_time", "created_at", "timestamp", "send_time")


def _first(item: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((item[key] for key in keys if item.get(key) not in (None, "")), None)


def _occurred_at(value: Any) -> str:
    if isinstance(value, (int, float)):
        stamp = float(value) / 1000 if value > 10_000_000_000 else float(value)
        return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()
    if value:
        return str(value)
    return datetime.now(timezone.utc).isoformat()


def extract_interactions(payload: Any, source_type: str) -> list[dict[str, Any]]:
    """Normalize likely message/comment records from creator-center JSON responses."""
    found: dict[str, dict[str, Any]] = {}

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            content = _first(value, CONTENT_KEYS)
            sender = _first(value, SENDER_KEYS)
            if content is not None and (sender is not None or _first(value, ID_KEYS) is not None):
                raw_id = _first(value, ID_KEYS)
                kind = source_type
                parent = value.get("parent_comment_id") or value.get("reply_to_comment_id") or value.get("root_comment_id")
                if source_type == "comment" and parent:
                    kind = "comment_reply"
                if kind in {"direct_message", "comment", "comment_reply"}:
                    occurred = _occurred_at(_first(value, TIME_KEYS))
                    stable_id = str(raw_id or sha256(
                        f"{kind}|{sender}|{content}|{occurred}".encode("utf-8")
                    ).hexdigest())
                    found[stable_id] = {
                        "platform_message_id": stable_id,
                        "interaction_type": kind,
                        "sender_name": str(sender or "未知用户"),
                        "sender_avatar_url": value.get("avatar") or value.get("avatar_url"),
                        "content": str(content),
                        "subject_title": value.get("note_title") or value.get("video_title") or value.get("title"),
                        "platform_url": value.get("url") or value.get("share_url"),
                        "occurred_at": occurred,
                        "raw_payload": value,
                    }
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    return list(found.values())
