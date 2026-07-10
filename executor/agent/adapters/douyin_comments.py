from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def select_recent_douyin_items(items: list[dict[str, Any]], limit: int = 30) -> list[dict[str, Any]]:
    return items[:limit]


def normalize_douyin_comments(work: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
    work_id = str(work.get("item_id_plain") or work.get("item_id") or "")
    title = str(work.get("title") or "未命名作品")
    messages = []
    for comment in payload.get("comment_info_list") or []:
        comment_id = str(comment.get("comment_id") or "").strip()
        content = str(comment.get("text") or "").strip()
        if not comment_id or not content:
            continue
        user = comment.get("user_info") or {}
        created = comment.get("create_time")
        try:
            occurred_at = datetime.fromtimestamp(int(created), tz=timezone.utc).isoformat()
        except (TypeError, ValueError, OSError):
            occurred_at = datetime.now(timezone.utc).isoformat()
        messages.append({
            "platform_message_id": f"douyin-comment-{comment_id}",
            "interaction_type": "comment_reply" if int(comment.get("level") or 1) > 1 else "comment",
            "sender_name": str(user.get("screen_name") or "未知用户"),
            "sender_avatar_url": user.get("avatar_url") or None,
            "content": content,
            "subject_title": title[:300],
            "platform_url": f"https://www.douyin.com/video/{work_id}" if work_id else None,
            "occurred_at": occurred_at,
            "raw_payload": {
                "work_id": work_id,
                "reply_count": int(comment.get("reply_count") or 0),
            },
        })
    return messages
