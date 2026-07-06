from datetime import datetime, timezone
from typing import Any


def _first_url(value: Any) -> str | None:
    if isinstance(value, dict):
        urls = value.get("url_list")
        if isinstance(urls, list) and urls:
            return str(urls[0])
    return None


def parse_douyin_work_list(payload: dict[str, Any]) -> dict[str, Any]:
    videos: list[dict[str, Any]] = []
    for item in payload.get("aweme_list") or []:
        status = item.get("status") or {}
        if (
            status.get("is_delete")
            or status.get("is_private")
            or status.get("is_prohibited")
            or status.get("private_status") not in (None, 0)
        ):
            continue
        video = item.get("video") or {}
        statistics = item.get("statistics") or {}
        share_info = item.get("share_info") or {}
        aweme_id = str(item.get("aweme_id") or item.get("item_id") or "")
        if not aweme_id:
            continue
        created_at = datetime.fromtimestamp(int(item.get("create_time") or 0), tz=timezone.utc).isoformat()
        videos.append({
            "platform_video_id": aweme_id,
            "title": str(item.get("caption") or item.get("desc") or item.get("item_title") or "未命名作品"),
            "published_at": created_at,
            "plays": statistics.get("play_count"),
            "likes": statistics.get("digg_count"),
            "comments": statistics.get("comment_count"),
            "shares": statistics.get("share_count"),
            "is_published": True,
            "platform_url": item.get("share_url") or share_info.get("share_url"),
            "cover_url": _first_url(video.get("cover")) or _first_url(item.get("Cover")),
        })
    return {
        "videos": videos,
        "published_count": len(videos),
        "has_more": bool(payload.get("has_more")),
    }
