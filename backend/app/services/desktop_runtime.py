import secrets
import socket

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import hash_password
from ..models import ExecutorNode


DESKTOP_EXECUTOR_NAME = "本机自动执行终端"


def register_desktop_executor(
    db: Session,
    *,
    name: str = DESKTOP_EXECUTOR_NAME,
    hostname: str | None = None,
) -> tuple[ExecutorNode, str]:
    """Create or refresh the private executor used by the standalone app."""
    raw_token = secrets.token_urlsafe(32)
    node = db.scalar(select(ExecutorNode).where(ExecutorNode.name == name))
    if node is None:
        node = ExecutorNode(name=name, token_hash=hash_password(raw_token))
        db.add(node)
    else:
        node.token_hash = hash_password(raw_token)
    node.enabled = True
    node.status = "offline"
    node.hostname = hostname or socket.gethostname()
    node.capabilities = [
        "open_login",
        "prepare_publish",
        "collect_interactions",
        "inspect_login_identity",
        "persistent_chrome_profiles",
        "standalone_desktop",
    ]
    db.commit()
    db.refresh(node)
    return node, raw_token
