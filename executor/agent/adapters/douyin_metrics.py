import re
from typing import Any

from .base import parse_metric_number


def _value_after_label(text: str, label: str) -> int | None:
    match = re.search(rf"(?:^|\n)\s*{re.escape(label)}\s*\n\s*([+-]?[\d,.万亿]+)", text)
    return parse_metric_number(match.group(1)) if match else None


def parse_douyin_home_text(text: str) -> dict[str, Any]:
    overview_anchor = next((anchor for anchor in ("账号总览", "数据总览") if anchor in text), "")
    overview = text.split(overview_anchor, 1)[1] if overview_anchor else ""
    profile = text.split(overview_anchor, 1)[0] if overview_anchor else text
    plays_match = re.search(r"近7日.*?播放量\s*\n\s*播放量\s*\n\s*([\d,.万亿]+)", overview, re.S)
    metrics = {
        "followers": _value_after_label(profile, "粉丝"),
        "plays": parse_metric_number(plays_match.group(1)) if plays_match else None,
        "likes": _value_after_label(profile, "获赞"),
        "comments": _value_after_label(overview, "作品评论"),
        "published_count": None,
    }
    missing = [key for key, value in metrics.items() if value is None]
    return {
        "metrics": metrics,
        "metric_scopes": {
            "followers": "lifetime",
            "plays": "last_7_days",
            "likes": "lifetime",
            "comments": "last_7_days",
            "published_count": "unavailable",
        },
        "missing_metrics": missing,
        "completeness": "complete" if not missing else "partial",
    }
