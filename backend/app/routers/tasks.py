from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from ..audit import write_audit
from ..auth import get_current_user, require_roles
from ..database import get_db
from ..models import AccountArchive, Asset, ExecutorCommand, JobStatus, PlatformAccount, PublishJob, PublishTask, Role, User, utc_now
from ..schemas import PublishJobConfirm, PublishTaskCreate, PublishTaskOut
from ..services.serializers import task_out
from ..services.task_queue import enqueue_publish_job, normalize_scheduled_at


router = APIRouter(prefix="/tasks", tags=["tasks"])


def recompute_task_status(task: PublishTask) -> JobStatus:
    statuses = {job.status for job in task.jobs}
    if statuses and statuses == {JobStatus.published}:
        return JobStatus.published
    if JobStatus.published in statuses and JobStatus.failed in statuses:
        return JobStatus.partial_success
    if JobStatus.waiting_confirmation in statuses:
        return JobStatus.waiting_confirmation
    if JobStatus.running in statuses:
        return JobStatus.running
    if statuses and statuses <= {JobStatus.failed, JobStatus.cancelled}:
        return JobStatus.failed
    return JobStatus.pending


def get_task_or_404(db: Session, task_id: str) -> PublishTask:
    task = db.scalar(
        select(PublishTask)
        .where(PublishTask.id == task_id)
        .options(selectinload(PublishTask.jobs), selectinload(PublishTask.asset))
    )
    if not task:
        raise HTTPException(status_code=404, detail="发布任务不存在")
    return task


@router.get("", response_model=list[PublishTaskOut])
def list_tasks(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[PublishTaskOut]:
    tasks = db.scalars(
        select(PublishTask)
        .options(selectinload(PublishTask.jobs), selectinload(PublishTask.asset))
        .order_by(PublishTask.created_at.desc())
    )
    return [task_out(db, task) for task in tasks]


@router.post("", response_model=PublishTaskOut, status_code=201)
def create_task(
    payload: PublishTaskCreate,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> PublishTaskOut:
    asset = db.get(Asset, payload.asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="素材不存在")
    account_ids = list(dict.fromkeys(payload.account_ids))
    archived_ids = select(AccountArchive.account_id)
    accounts = list(
        db.scalars(
            select(PlatformAccount).where(
                PlatformAccount.id.in_(account_ids),
                ~PlatformAccount.id.in_(archived_ids),
            )
        )
    )
    if len(accounts) != len(account_ids):
        raise HTTPException(status_code=400, detail="包含不存在的发布账号")

    scheduled_at = normalize_scheduled_at(payload.scheduled_at)
    task = PublishTask(
        name=payload.name,
        asset_id=asset.id,
        scheduled_at=scheduled_at,
        platform_overrides=payload.platform_overrides,
        created_by=user.id,
    )
    db.add(task)
    db.flush()
    for account in accounts:
        job = PublishJob(task_id=task.id, account_id=account.id)
        db.add(job)
        db.flush()
        if scheduled_at is None or scheduled_at <= utc_now():
            enqueue_publish_job(db, task=task, job=job, account=account)
    write_audit(db, user=user, action="publish_task.create", resource_type="publish_task", resource_id=task.id, detail={"accounts": account_ids}, request=request)
    db.commit()
    task = get_task_or_404(db, task.id)
    return task_out(db, task)


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager))],
) -> None:
    task = get_task_or_404(db, task_id)
    job_ids = [job.id for job in task.jobs]
    if job_ids:
        db.execute(delete(ExecutorCommand).where(ExecutorCommand.publish_job_id.in_(job_ids)))
    task_name = task.name
    db.delete(task)
    db.flush()
    write_audit(
        db,
        user=user,
        action="publish_task.delete",
        resource_type="publish_task",
        resource_id=task_id,
        detail={"name": task_name, "job_count": len(job_ids)},
        request=request,
    )
    db.commit()


@router.post("/{task_id}/jobs/{job_id}/confirm", response_model=PublishTaskOut)
def confirm_published(
    task_id: str,
    job_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
    payload: PublishJobConfirm | None = Body(default=None),
) -> PublishTaskOut:
    task = get_task_or_404(db, task_id)
    job = next((item for item in task.jobs if item.id == job_id), None)
    if not job:
        raise HTTPException(status_code=404, detail="发布子任务不存在")
    if job.status != JobStatus.waiting_confirmation:
        raise HTTPException(status_code=409, detail="该任务当前不等待确认")
    job.status = JobStatus.published
    job.progress = 100
    job.completed_at = utc_now()
    job.requires_human_reason = None
    if payload and payload.platform_url:
        job.platform_url = payload.platform_url
    task.status = recompute_task_status(task)
    write_audit(db, user=user, action="publish_job.confirm", resource_type="publish_job", resource_id=job.id, request=request)
    db.commit()
    return task_out(db, get_task_or_404(db, task.id))


@router.post("/{task_id}/jobs/{job_id}/retry", response_model=PublishTaskOut)
def retry_job(
    task_id: str,
    job_id: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles(Role.super_admin, Role.manager, Role.operator))],
) -> PublishTaskOut:
    task = get_task_or_404(db, task_id)
    job = next((item for item in task.jobs if item.id == job_id), None)
    if not job:
        raise HTTPException(status_code=404, detail="发布子任务不存在")
    if job.status not in {JobStatus.failed, JobStatus.cancelled}:
        raise HTTPException(status_code=409, detail="仅失败或取消任务可以重试")
    job.status = JobStatus.pending
    job.progress = 0
    job.error_message = None
    job.requires_human_reason = None
    account = db.get(PlatformAccount, job.account_id)
    if not account:
        raise HTTPException(status_code=409, detail="发布账号已不存在")
    enqueue_publish_job(db, task=task, job=job, account=account)
    task.status = recompute_task_status(task)
    write_audit(db, user=user, action="publish_job.retry", resource_type="publish_job", resource_id=job.id, request=request)
    db.commit()
    return task_out(db, get_task_or_404(db, task.id))
