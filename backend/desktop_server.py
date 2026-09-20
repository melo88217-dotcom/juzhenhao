import argparse
import os
from pathlib import Path

import uvicorn
from fastapi import Header, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import ExecutorNode
from app.services.desktop_runtime import DESKTOP_EXECUTOR_NAME, register_desktop_executor


def require_desktop_token(x_desktop_token: str = Header(default="")) -> None:
    expected = os.environ.get("DESKTOP_BOOTSTRAP_TOKEN", "")
    if not expected or not secrets_compare(x_desktop_token, expected):
        raise HTTPException(status_code=401, detail="桌面运行时认证失败")


def secrets_compare(value: str, expected: str) -> bool:
    import secrets

    return secrets.compare_digest(value.encode("utf-8"), expected.encode("utf-8"))


def configure_desktop_routes() -> None:
    # These routes exist only in the standalone executable. The normal LAN
    # application imports app.main directly and never exposes them.

    @app.post("/api/desktop/bootstrap-executor")
    def desktop_bootstrap(x_desktop_token: str = Header(default="")) -> dict[str, str]:
        require_desktop_token(x_desktop_token)
        with SessionLocal() as db:
            node, raw_token = register_desktop_executor(db)
            return {"id": node.id, "name": node.name, "token": raw_token}

    @app.get("/api/desktop/status")
    def desktop_status(x_desktop_token: str = Header(default="")) -> dict:
        require_desktop_token(x_desktop_token)
        with SessionLocal() as db:
            node = db.scalar(select(ExecutorNode).where(ExecutorNode.name == DESKTOP_EXECUTOR_NAME))
            return {
                "ok": True,
                "executor": None if node is None else {
                    "id": node.id,
                    "status": node.status,
                    "last_heartbeat_at": node.last_heartbeat_at.isoformat() if node.last_heartbeat_at else None,
                },
            }


def configure_frontend(static_dir: Path) -> None:
    static_root = static_dir.resolve()
    index_file = static_root / "index.html"
    if not index_file.is_file():
        raise RuntimeError(f"前端资源不存在：{index_file}")

    @app.get("/{requested_path:path}", include_in_schema=False)
    def frontend(requested_path: str):
        candidate = (static_root / requested_path).resolve()
        try:
            candidate.relative_to(static_root)
        except ValueError:
            return FileResponse(index_file)
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_file)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="致雅传媒单机版后台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--static-dir", required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    configure_desktop_routes()
    configure_frontend(Path(args.static_dir))
    uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
