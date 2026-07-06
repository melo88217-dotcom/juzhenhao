from datetime import datetime, timezone
from typing import Any


def parse_xiaohongshu_note_list(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data") or {}
    notes = data.get("notes") or []
    videos: list[dict[str, Any]] = []
    for note in notes:
        note_type = str(note.get("type") or "")
        if note_type not in {"video", "normal", "image"}:
            continue
        if str(note.get("tab_status")) != "1" or str(note.get("permission_code")) != "0":
            continue
        if note.get("is_deleted") or note.get("deleted"):
            continue
        note_id = str(note.get("id") or note.get("note_id") or "")
        visible_time = note.get("visible_time") or note.get("publish_time")
        if not note_id or not visible_time:
            continue
        images = note.get("images_list") or []
        cover_url = images[0].get("url") if images and isinstance(images[0], dict) else None
        token = str(note.get("xsec_token") or "")
        platform_url = f"https://www.xiaohongshu.com/explore/{note_id}"
        if token:
            platform_url += f"?xsec_token={token}"
        videos.append({
            "platform_video_id": note_id,
            "title": str(note.get("display_title") or note.get("title") or "未命名作品"),
            "published_at": datetime.fromtimestamp(int(visible_time), tz=timezone.utc).isoformat(),
            "plays": note.get("view_count"),
            "likes": note.get("likes"),
            "comments": note.get("comments_count"),
            "shares": note.get("shared_count"),
            "is_published": True,
            "platform_url": platform_url,
            "cover_url": cover_url,
            "raw_payload": {"content_type": "video" if note_type == "video" else "image"},
        })
    next_page = data.get("page", -1)
    return {
        "videos": videos,
        "published_count": len(videos),
        "has_more": next_page not in (-1, None),
        "next_page": next_page,
        "total": data.get("total"),
    }
