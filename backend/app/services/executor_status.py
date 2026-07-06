from datetime import timedelta

from ..models import ExecutorNode, utc_now


def is_executor_online(node: ExecutorNode | None, *, threshold_seconds: int = 45) -> bool:
    if not node or not node.enabled or not node.last_heartbeat_at:
        return False
    return node.last_heartbeat_at > utc_now() - timedelta(seconds=threshold_seconds)
