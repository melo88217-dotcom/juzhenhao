from datetime import datetime, timezone
from typing import Any


def _items_and_page(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = payload.get("data") or payload
    photo_list = data.get("photoList") or {}
    items = data.get("list") or data.get("photoList") or []
    if isinstance(items, dict):
        items = items.get("photoItems") or items.get("list") or []
    return list(items), photo_list if isinstance(photo_list, dict) else {}


def _is_public_published(item: dict[str, Any]) -> bool:
    if item.get("isDeleted") or item.get("deleted") or item.get("isPrivate") or item.get("private"):
        return False
    if item.get("publishStatus") is not None and str(item.get("publishStatus")) != "4":
        return False
    # 快手作品管理的“已发布”页仍会返回私密作品：photoStatus=1 为私密，0 为公开。
    if item.get("photoStatus") is not None and str(item.get("photoStatus")) != "0":
        return False
    if item.get("permission") is not None and str(item.get("permission")) not in {"0", "public"}:
        return False
    return True


def _timestamp(value: Any) -> str:
    number = int(value or 0)
    if number > 10_000_000_000:
        number //= 1000
    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()


def parse_kuaishou_work_list(payload: dict[str, Any]) -> dict[str, Any]:
    items, photo_list = _items_and_page(payload)
    videos: list[dict[str, Any]] = []
    for item in items:
        if not _is_public_published(item):
            continue
        work_id = str(item.get("workId") or item.get("photoId") or item.get("photo_id") or "")
        published_at = item.get("uploadTime") or item.get("publishTime") or item.get("timestamp")
        if not work_id or not published_at:
            continue
        videos.append({
            "platform_video_id": work_id,
            "title": str(item.get("title") or item.get("caption") or "未命名作品"),
            "published_at": _timestamp(published_at),
            "plays": item.get("playCount", item.get("viewCount")),
            "likes": item.get("likeCount"),
            "comments": item.get("commentCount"),
            "shares": item.get("shareCount"),
            "is_published": True,
            "platform_url": item.get("shareUrl") or f"https://www.kuaishou.com/short-video/{work_id}",
            "cover_url": item.get("publishCoverUrl") or item.get("coverUrl") or item.get("cover"),
            "raw_payload": {"content_type": "image" if item.get("showAtlasIcon") is True else "video"},
        })
    total = payload.get("total")
    data = payload.get("data") or {}
    if total is None and isinstance(data, dict):
        total = data.get("total") or photo_list.get("totalCount")
    has_more = bool(payload.get("hasMore") or payload.get("has_more"))
    if isinstance(data, dict):
        has_more = has_more or bool(data.get("hasMore") or data.get("has_more"))
        if total is not None:
            has_more = len(items) < int(total)
    return {"videos": videos, "published_count": len(videos), "has_more": has_more, "total": total}
