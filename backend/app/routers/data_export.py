from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import PlatformAccount, User, Video


router = APIRouter(prefix="/data", tags=["data"])


@router.get("/export.xlsx")
def export_excel(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> StreamingResponse:
    workbook = Workbook()
    account_sheet = workbook.active
    account_sheet.title = "账号数据"
    account_sheet.append(["平台", "账号", "分组", "负责人", "登录状态", "最后同步时间"])
    for account in db.scalars(select(PlatformAccount).order_by(PlatformAccount.platform, PlatformAccount.display_name)):
        account_sheet.append([
            account.platform.value,
            account.display_name,
            account.group_name,
            account.owner_name,
            "有效" if account.login_valid else "需登录",
            account.last_synced_at.isoformat(sep=" ", timespec="minutes") if account.last_synced_at else "",
        ])
    video_sheet = workbook.create_sheet("视频数据")
    video_sheet.append(["平台", "账号", "标题", "发布时间", "播放", "点赞", "评论", "分享", "链接"])
    for video in db.scalars(
        select(Video).where(Video.is_published.is_(True)).order_by(Video.published_at.desc())
    ):
        account = db.get(PlatformAccount, video.account_id)
        video_sheet.append([
            account.platform.value if account else "",
            account.display_name if account else "",
            video.title,
            video.published_at.isoformat(sep=" ", timespec="minutes"),
            video.plays,
            video.likes,
            video.comments,
            video.shares,
            video.platform_url,
        ])
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="zhiyamedia-data.xlsx"'},
    )
