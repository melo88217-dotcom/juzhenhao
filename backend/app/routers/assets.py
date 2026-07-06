import shutil
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..config import get_settings
from ..database import get_db
from ..models import Asset, PublishTask, Role, User
from ..schemas import AssetOut


router = APIRouter(prefix="/assets", tags=["assets"])
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_VIDEO_SIZE = 2 * 1024 * 1024 * 1024


def _save_upload(upload: UploadFile, destination: Path) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with destination.open("wb") as target:
        while chunk := upload.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_VIDEO_SIZE:
                target.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="视频文件不能超过2GB")
            target.write(chunk)
    return size


@router.get("", response_model=list[AssetOut])
def list_assets(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[Asset]:
    return list(db.scalars(select(Asset).order_by(Asset.created_at.desc())))


@router.post("", response_model=AssetOut, status_code=201)
def upload_asset(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
    title: Annotated[str, Form(min_length=1, max_length=300)],
    description: Annotated[str, Form()] = "",
    video: UploadFile = File(...),
    cover: UploadFile | None = File(default=None),
) -> Asset:
    video_ext = Path(video.filename or "").suffix.lower()
    if video_ext not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 MP4、MOV、M4V、WEBM 视频")
    if cover and Path(cover.filename or "").suffix.lower() not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="封面仅支持 JPG、PNG、WEBP")

    settings = get_settings()
    asset_id = str(uuid.uuid4())
    video_path = settings.storage_path / "videos" / f"{asset_id}{video_ext}"
    size = _save_upload(video, video_path)
    cover_path: Path | None = None
    if cover:
        cover_ext = Path(cover.filename or "").suffix.lower()
        cover_path = settings.storage_path / "covers" / f"{asset_id}{cover_ext}"
        _save_upload(cover, cover_path)

    asset = Asset(
        id=asset_id,
        title=title,
        description=description,
        video_path=str(video_path),
        cover_path=str(cover_path) if cover_path else None,
        file_size=size,
        created_by=user.id,
    )
    db.add(asset)
    write_audit(db, user=user, action="asset.upload", resource_type="asset", resource_id=asset.id, detail={"filename": video.filename}, request=request)
    db.commit()
    db.refresh(asset)
    return asset


@router.delete("/{asset_id}", status_code=204)
def delete_asset(
    asset_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> None:
    asset = db.get(Asset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="素材不存在")
    if db.scalar(select(PublishTask.id).where(PublishTask.asset_id == asset.id).limit(1)):
        raise HTTPException(status_code=409, detail="该素材已被发布任务引用，不能删除")

    paths = [Path(path_value) for path_value in (asset.video_path, asset.cover_path) if path_value]
    write_audit(db, user=user, action="asset.delete", resource_type="asset", resource_id=asset.id, request=request)
    db.delete(asset)
    db.commit()
    for path in paths:
        path.unlink(missing_ok=True)
