from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _first(item: dict[str, Any], *keys: str) -> Any:
    return next((item[key] for key in keys if item.get(key) not in (None, "")), None)


def _number(item: dict[str, Any], *keys: str) -> int | None:
    value = _first(item, *keys)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.replace(",", ""))
        except ValueError:
            return None
    return None


def _is_public_published(item: dict[str, Any]) -> bool:
    visible_type = _first(item, "visibleType", "visible_type", "privacyType", "privacy_type")
    if visible_type not in (None, 1, "1", "public", "PUBLIC"):
        return False
    if any(bool(item.get(key)) for key in ("isPrivate", "is_private", "isDeleted", "is_deleted")):
        return False
    status_text = str(_first(item, "statusText", "status_text", "auditStatusText") or "").lower()
    if any(word in status_text for word in ("审核", "失败", "删除", "下架", "等待", "review", "reject", "delete")):
        return False
    return True


def _content_type(item: dict[str, Any]) -> str:
    desc = item.get("desc") if isinstance(item.get("desc"), dict) else {}
    media_type = _first(desc, "mediaType", "media_type") or _first(item, "mediaType", "media_type")
    return "image" if media_type in (2, "2", "image", "photo") else "video"


def parse_wechat_channels_post_pages(pages: list[dict[str, Any]]) -> dict[str, Any]:
    videos: dict[str, dict[str, Any]] = {}
    total = 0
    for payload in pages:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        total = max(total, int(data.get("totalCount") or data.get("total_count") or 0))
        items = data.get("list") or data.get("items") or data.get("objectList") or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not _is_public_published(item):
                continue
            post_id = _first(item, "objectId", "object_id", "exportId", "export_id", "id")
            created = _first(item, "createTime", "create_time", "postTime", "post_time")
            if not post_id or created is None:
                continue
            timestamp = float(created)
            if timestamp > 10_000_000_000:
                timestamp /= 1000
            desc = item.get("desc") if isinstance(item.get("desc"), dict) else {}
            media = desc.get("media") if isinstance(desc.get("media"), list) else []
            first_media = media[0] if media and isinstance(media[0], dict) else {}
            content_type = _content_type(item)
            title = str(
                _first(item, "title", "description", "descText")
                or _first(desc, "title", "description", "desc")
                or ("图文作品" if content_type == "image" else "视频作品")
            ).strip()
            videos[str(post_id)] = {
                "platform_video_id": str(post_id),
                "title": title[:300],
                "published_at": datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(),
                "plays": _number(item, "readCount", "playCount", "viewCount", "browseCount"),
                "likes": _number(item, "likeCount", "favCount"),
                "comments": _number(item, "commentCount"),
                "shares": _number(item, "forwardCount", "shareCount"),
                "is_published": True,
                "cover_url": _first(first_media, "thumbUrl", "coverUrl", "url"),
                "platform_url": _first(item, "shareUrl", "url"),
                "raw_payload": {"content_type": content_type, "visible_type": item.get("visibleType")},
            }
    ordered = sorted(videos.values(), key=lambda item: item["published_at"], reverse=True)
    return {"videos": ordered, "published_count": len(ordered), "source_total": total}
