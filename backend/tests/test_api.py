import os
import inspect as pyinspect
import base64
import tempfile
from io import BytesIO
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

_TEST_DIR = tempfile.TemporaryDirectory(prefix="zhiyamedia-tests-", ignore_cleanup_errors=True)
_TEST_DB_PATH = Path(_TEST_DIR.name) / "test-api.db"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-tests"
os.environ["MATRIX_ASSET_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode()
os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "test-admin-password"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["SCHEDULER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from sqlalchemy import create_engine, inspect, select, text  # noqa: E402

from app import database  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app import main as main_module  # noqa: E402
from app.auth import verify_password  # noqa: E402
from app.models import (  # noqa: E402
    AccountDeviceBinding,
    Asset,
    AuditLog,
    ExecutorCommand,
    ExecutorNode,
    IdentityAsset,
    InteractionBaseline,
    InteractionConversationCursor,
    JobStatus,
    MobileDevice,
    PhoneAsset,
    PlatformAccount,
    PublishJob,
    PublishTask,
    TalentAccountBinding,
    TalentDeviceBinding,
    TalentProfile,
    Video,
    utc_now,
)
from app.services import task_queue  # noqa: E402
from app.services.desktop_runtime import register_desktop_executor  # noqa: E402


def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "test-admin-password"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_scheduler_runs_blocking_database_work_outside_event_loop() -> None:
    source = pyinspect.getsource(main_module.scheduler_worker)
    assert "asyncio.to_thread" in source


def test_desktop_executor_registration_is_stable_and_rotates_token() -> None:
    database.Base.metadata.create_all(bind=database.engine)
    with SessionLocal() as db:
        first_node, first_token = register_desktop_executor(db, name="测试单机执行端", hostname="DESKTOP-A")
        node_id = first_node.id
        assert verify_password(first_token, first_node.token_hash)

        second_node, second_token = register_desktop_executor(db, name="测试单机执行端", hostname="DESKTOP-B")
        assert second_node.id == node_id
        assert second_node.hostname == "DESKTOP-B"
        assert second_node.status == "offline"
        assert second_token != first_token
        assert verify_password(second_token, second_node.token_hash)
        assert not verify_password(first_token, second_node.token_hash)


def test_dashboard_and_drilldown() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        dashboard = client.get("/api/dashboard?days=7", headers=headers)
        assert dashboard.status_code == 200
        payload = dashboard.json()
        assert len(payload["stats"]) == 7
        assert {item["key"] for item in payload["stats"]} >= {"videoPlays", "imagePlays"}
        assert len(payload["platforms"]) == 4
        assert {item["platform"] for item in payload["platforms"]} == {
            "douyin", "wechat_channels", "xiaohongshu", "kuaishou"
        }
        assert all("video_plays" in item and "image_plays" in item for item in payload["platforms"])
        assert len(payload["trend"]) == 7
        accounts = client.get("/api/accounts", headers=headers).json()
        assert len(accounts) >= 10
        detail = client.get(f"/api/accounts/{accounts[0]['id']}", headers=headers)
        assert detail.status_code == 200
        assert len(detail.json()["snapshots"]) == 31


def test_dashboard_can_be_scoped_to_one_account() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        accounts = client.get("/api/accounts", headers=headers).json()
        tasks = client.get("/api/tasks", headers=headers).json()
        account_id = tasks[0]["jobs"][0]["account_id"]
        account = next(item for item in accounts if item["id"] == account_id)

        response = client.get(f"/api/dashboard?days=7&account_id={account_id}", headers=headers)

        assert response.status_code == 200, response.text
        payload = response.json()
        stats = {item["key"]: item["value"] for item in payload["stats"]}
        assert stats["accounts"] == 1
        assert stats["followers"] == account["latest_metrics"]["followers"]
        assert sum(item["accounts"] for item in payload["platforms"]) == 1
        assert payload["trend"][-1]["followers"] == account["latest_metrics"]["followers"]
        assert [item["id"] for item in payload["account_health"]] == [account_id]
        assert payload["recent_tasks"]
        assert all(any(job["account_id"] == account_id for job in task["jobs"]) for task in payload["recent_tasks"])


def test_bilibili_is_not_available_for_new_accounts() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        response = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "bilibili",
                "handle": f"legacy-bilibili-{uuid4().hex}",
                "display_name": "不再支持的新账号",
            },
        )
        assert response.status_code == 422


def test_executor_can_pair_with_one_time_code() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        created = client.post(
            "/api/executors/pairing-codes",
            headers=headers,
            json={"name": f"运营电脑-{uuid4().hex[:8]}"},
        )
        assert created.status_code == 201, created.text
        pairing = created.json()
        assert len(pairing["code"]) == 8

        redeemed = client.post(
            "/api/executors/pair",
            json={"code": pairing["code"], "hostname": "OPS-PC-01"},
        )
        assert redeemed.status_code == 200, redeemed.text
        device = redeemed.json()
        assert device["id"]
        assert device["token"]
        assert device["hostname"] == "OPS-PC-01"

        reused = client.post(
            "/api/executors/pair",
            json={"code": pairing["code"], "hostname": "OPS-PC-02"},
        )
        assert reused.status_code == 409


def test_disabled_executor_can_be_removed_without_deleting_history() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"待移除终端-{suffix}"}
        ).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"remove-node-{suffix}",
                "display_name": "终端移除测试账号",
                "executor_id": node["id"],
            },
        ).json()
        with SessionLocal() as db:
            command = ExecutorCommand(
                executor_id=node["id"],
                account_id=account["id"],
                kind="collect_account",
                status="completed",
            )
            db.add(command)
            db.commit()
            command_id = command.id

        enabled_delete = client.delete(f"/api/executors/{node['id']}", headers=headers)
        assert enabled_delete.status_code == 409

        client.post(f"/api/executors/{node['id']}/disable", headers=headers)
        removed = client.delete(f"/api/executors/{node['id']}", headers=headers)
        assert removed.status_code == 204, removed.text

    with SessionLocal() as db:
        assert db.get(ExecutorNode, node["id"]) is None
        assert db.get(PlatformAccount, account["id"]).executor_id is None
        historical = db.get(ExecutorCommand, command_id)
        assert historical is not None
        assert historical.executor_id is None


def test_create_publish_task_and_confirmation_guard() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        accounts = client.get("/api/accounts", headers=headers).json()
        assets = client.get("/api/assets", headers=headers).json()
        response = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "API 测试发布",
                "asset_id": assets[0]["id"],
                "account_ids": [accounts[0]["id"], accounts[3]["id"]],
                "platform_overrides": {"douyin": {"title": "抖音专属标题"}},
            },
        )
        assert response.status_code == 201, response.text
        task = response.json()
        assert len(task["jobs"]) == 2
        guarded = client.post(
            f"/api/tasks/{task['id']}/jobs/{task['jobs'][0]['id']}/confirm",
            headers=headers,
        )
        assert guarded.status_code == 409


def test_executor_prepares_job_for_human_confirmation() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        node_response = client.post("/api/executors", headers=headers, json={"name": "测试执行端"})
        assert node_response.status_code in {201, 409}
        if node_response.status_code == 409:
            # Database may persist across local reruns; create a unique node name.
            node_response = client.post(
                "/api/executors",
                headers=headers,
                json={"name": f"测试执行端-{os.getpid()}"},
            )
        node = node_response.json()
        node_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        heartbeat = client.post(
            "/api/executors/heartbeat",
            headers=node_headers,
            json={"hostname": "TEST-PC", "version": "0.1.0", "capabilities": ["prepare_publish"]},
        )
        assert heartbeat.status_code == 200
        command = client.post("/api/executors/commands/claim", headers=node_headers)
        assert command.status_code == 200
        if command.json() is not None:
            reported = client.post(
                f"/api/executors/commands/{command.json()['id']}/report",
                headers=node_headers,
                json={
                    "status": "completed",
                    "result": {"page_ready": True},
                    "requires_human_reason": "页面已填写，请人工确认",
                },
            )
            assert reported.status_code == 204


def test_manual_sync_and_excel_export() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"手动同步终端-{uuid4().hex}"},
        ).json()
        client.post(
            f"/api/accounts/{account['id']}/executor",
            headers=headers,
            json={"executor_id": node["id"]},
        )
        sync = client.post(f"/api/accounts/{account['id']}/sync", headers=headers)
        assert sync.status_code == 202
        exported = client.get("/api/data/export.xlsx", headers=headers)
        assert exported.status_code == 200
        assert exported.content[:2] == b"PK"


def test_full_published_sync_is_disabled() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"full-published-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"full-published-{suffix}",
                "display_name": "全量核对测试账号",
                "executor_id": node["id"],
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            db.add(Video(
                account_id=account["id"],
                platform_video_id=f"known-{suffix}",
                title="已有作品",
                published_at=utc_now(),
                last_synced_at=utc_now(),
            ))
            db.commit()

        response = client.post(
            f"/api/accounts/{account['id']}/sync?full_published=true",
            headers=headers,
        )

        assert response.status_code == 409, response.text
        assert "视频数据监控已关闭" in response.json()["detail"]


def test_account_can_be_updated_and_deleted() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"账号编辑终端-{suffix}"},
        ).json()
        created = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"editable-{suffix}",
                "display_name": "待修改账号",
                "tags": [],
            },
        )
        assert created.status_code == 201, created.text
        account_id = created.json()["id"]

        updated = client.patch(
            f"/api/accounts/{account_id}",
            headers=headers,
            json={
                "display_name": "已修改账号",
                "owner_name": "测试负责人",
                "group_name": "",
                "project_name": "",
                "executor_id": node["id"],
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["display_name"] == "已修改账号"
        assert updated.json()["owner_name"] == "测试负责人"
        assert updated.json()["group_name"] == ""
        assert updated.json()["project_name"] == ""
        assert updated.json()["executor_id"] == node["id"]

        invalid_executor = client.patch(
            f"/api/accounts/{account_id}",
            headers=headers,
            json={"display_name": "不应部分保存", "executor_id": "missing-executor"},
        )
        assert invalid_executor.status_code == 404, invalid_executor.text
        unchanged = client.get(f"/api/accounts/{account_id}", headers=headers).json()
        assert unchanged["display_name"] == "已修改账号"
        assert unchanged["executor_id"] == node["id"]

        deleted = client.delete(f"/api/accounts/{account_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text
        assert client.get(f"/api/accounts/{account_id}", headers=headers).status_code == 404


def test_account_with_execution_history_can_be_permanently_deleted() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"删除历史终端-{uuid4().hex}"},
        ).json()
        client.post(
            f"/api/accounts/{account['id']}/executor",
            headers=headers,
            json={"executor_id": node["id"]},
        )
        sync = client.post(f"/api/accounts/{account['id']}/sync", headers=headers)
        command_id = sync.json()["command_id"]
        deleted = client.delete(f"/api/accounts/{account['id']}", headers=headers)
        assert deleted.status_code == 204, deleted.text
        assert client.get(f"/api/accounts/{account['id']}", headers=headers).status_code == 404

    with SessionLocal() as db:
        assert db.get(ExecutorCommand, command_id) is None


def test_account_can_be_archived_and_restored() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "wechat_channels",
                "handle": f"archive-{suffix}",
                "display_name": "归档功能测试账号",
                "tags": [],
            },
        ).json()

        archived = client.post(f"/api/accounts/{account['id']}/archive", headers=headers)
        assert archived.status_code == 204, archived.text
        active_ids = {item["id"] for item in client.get("/api/accounts", headers=headers).json()}
        archived_accounts = client.get("/api/accounts?archived=true", headers=headers).json()
        assert account["id"] not in active_ids
        assert any(item["id"] == account["id"] and item["archived"] for item in archived_accounts)
        assert client.post(f"/api/accounts/{account['id']}/sync", headers=headers).status_code == 409

        restored = client.post(f"/api/accounts/{account['id']}/restore", headers=headers)
        assert restored.status_code == 204, restored.text
        active_ids = {item["id"] for item in client.get("/api/accounts", headers=headers).json()}
        assert account["id"] in active_ids


def test_permanent_delete_cleans_publish_history() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "xiaohongshu",
                "handle": f"delete-{suffix}",
                "display_name": "彻底删除测试账号",
                "tags": [],
            },
        ).json()
        asset = client.get("/api/assets", headers=headers).json()[0]
        task = client.post(
            "/api/tasks",
            headers=headers,
            json={"name": "待级联删除任务", "asset_id": asset["id"], "account_ids": [account["id"]]},
        ).json()
        job_id = task["jobs"][0]["id"]

        deleted = client.delete(f"/api/accounts/{account['id']}", headers=headers)
        assert deleted.status_code == 204, deleted.text

    with SessionLocal() as db:
        assert db.get(PlatformAccount, account["id"]) is None
        assert db.get(PublishJob, job_id) is None
        assert db.get(PublishTask, task["id"]) is None


def test_asset_delete_rejects_referenced_asset_without_removing_file() -> None:
    suffix = uuid4().hex
    video_path = Path(_TEST_DIR.name) / f"referenced-{suffix}.mp4"
    video_path.write_bytes(b"test-video")
    with TestClient(app) as client:
        headers = auth_headers(client)
        with SessionLocal() as db:
            asset = Asset(title="被引用素材", description="", video_path=str(video_path), file_size=10)
            db.add(asset)
            db.commit()
            db.refresh(asset)
            asset_id = asset.id
        account = client.get("/api/accounts", headers=headers).json()[0]
        task = client.post(
            "/api/tasks",
            headers=headers,
            json={"name": "引用素材的任务", "asset_id": asset_id, "account_ids": [account["id"]]},
        )
        assert task.status_code == 201, task.text
        deleted = client.delete(f"/api/assets/{asset_id}", headers=headers)
        assert deleted.status_code == 409
        assert deleted.json()["detail"] == "该素材已被发布任务引用，不能删除"

    assert video_path.exists()
    with SessionLocal() as db:
        assert db.get(Asset, asset_id) is not None


def test_asset_delete_removes_unreferenced_asset_and_files() -> None:
    suffix = uuid4().hex
    video_path = Path(_TEST_DIR.name) / f"unreferenced-{suffix}.mp4"
    cover_path = Path(_TEST_DIR.name) / f"unreferenced-{suffix}.jpg"
    video_path.write_bytes(b"test-video")
    cover_path.write_bytes(b"test-cover")
    with TestClient(app) as client:
        headers = auth_headers(client)
        with SessionLocal() as db:
            asset = Asset(
                title="可删除素材",
                description="",
                video_path=str(video_path),
                cover_path=str(cover_path),
                file_size=10,
            )
            db.add(asset)
            db.commit()
            db.refresh(asset)
            asset_id = asset.id
        deleted = client.delete(f"/api/assets/{asset_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text

    assert not video_path.exists()
    assert not cover_path.exists()
    with SessionLocal() as db:
        assert db.get(Asset, asset_id) is None


def test_admin_can_create_role_scoped_user() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        response = client.post(
            "/api/users",
            headers=headers,
            json={
                "username": f"operator-{os.getpid()}",
                "password": "operator-test-password",
                "display_name": "测试运营",
                "role": "operator",
            },
        )
        assert response.status_code in {201, 409}
        users = client.get("/api/users", headers=headers)
        assert users.status_code == 200
        assert any(item["role"] == "operator" for item in users.json())


def test_future_publish_task_does_not_enter_executor_queue_early() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        asset = client.get("/api/assets", headers=headers).json()[0]
        response = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "预约发布不提前执行",
                "asset_id": asset["id"],
                "account_ids": [account["id"]],
                "scheduled_at": (utc_now() + timedelta(hours=2)).isoformat(),
            },
        )
        assert response.status_code == 201, response.text
        job_id = response.json()["jobs"][0]["id"]

    with SessionLocal() as db:
        command = db.scalar(select(ExecutorCommand).where(ExecutorCommand.publish_job_id == job_id))
        assert command is None


def test_retry_rebuilds_complete_publish_command() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        asset = client.get("/api/assets", headers=headers).json()[0]
        created = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "失败重试命令完整性",
                "asset_id": asset["id"],
                "account_ids": [account["id"]],
                "platform_overrides": {account["platform"]: {"title": "重试专属标题"}},
            },
        ).json()
        job_id = created["jobs"][0]["id"]

        with SessionLocal() as db:
            job = db.get(PublishJob, job_id)
            assert job is not None
            job.status = JobStatus.failed
            task = db.get(PublishTask, created["id"])
            assert task is not None
            task.status = JobStatus.failed
            db.commit()

        retried = client.post(f"/api/tasks/{created['id']}/jobs/{job_id}/retry", headers=headers)
        assert retried.status_code == 200, retried.text

    with SessionLocal() as db:
        commands = list(
            db.scalars(
                select(ExecutorCommand)
                .where(ExecutorCommand.publish_job_id == job_id)
                .order_by(ExecutorCommand.created_at.desc())
            )
        )
        assert len(commands) >= 2
        payload = commands[0].payload
        assert payload["platform"] == account["platform"]
        assert payload["account_id"] == account["id"]
        assert payload["asset"]["title"] == "重试专属标题"
        assert payload["asset"]["video_download_url"] == f"/executors/assets/{asset['id']}/video"
        assert "video_path" not in payload["asset"]


def test_executor_downloads_material_with_device_credentials(tmp_path: Path) -> None:
    material = tmp_path / "clip.mp4"
    material.write_bytes(b"authorized-video")
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"download-node-{uuid4().hex}"}
        ).json()
        with SessionLocal() as db:
            asset = Asset(
                title="安全下载测试",
                description="",
                video_path=str(material),
                file_size=material.stat().st_size,
            )
            db.add(asset)
            db.commit()
            asset_id = asset.id
        response = client.get(
            f"/api/executors/assets/{asset_id}/video",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
        )
        assert response.status_code == 200
        assert response.content == b"authorized-video"


def test_due_publish_task_is_enqueued_once() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        asset = client.get("/api/assets", headers=headers).json()[0]
        created = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "预约任务到点入队",
                "asset_id": asset["id"],
                "account_ids": [account["id"]],
                "scheduled_at": (utc_now() + timedelta(hours=2)).isoformat(),
            },
        ).json()
        job_id = created["jobs"][0]["id"]

    assert hasattr(task_queue, "enqueue_due_publish_jobs")
    with SessionLocal() as db:
        task = db.get(PublishTask, created["id"])
        assert task is not None
        task.scheduled_at = utc_now() - timedelta(seconds=1)
        db.commit()

        assert task_queue.enqueue_due_publish_jobs(db, now=utc_now()) == 1
        db.commit()
        assert task_queue.enqueue_due_publish_jobs(db, now=utc_now()) == 0

        commands = list(db.scalars(select(ExecutorCommand).where(ExecutorCommand.publish_job_id == job_id)))
        assert len(commands) == 1
        assert commands[0].payload["platform"] == account["platform"]


def test_daily_account_metric_sync_is_disabled() -> None:
    handle = f"daily-sync-{uuid4().hex}"
    with TestClient(app) as client:
        headers = auth_headers(client)
        created = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": handle,
                "display_name": "每日同步测试账号",
                "owner_name": "测试",
                "tags": [],
            },
        )
        assert created.status_code == 201, created.text
        account_id = created.json()["id"]

    assert hasattr(task_queue, "enqueue_daily_account_sync")
    with SessionLocal() as db:
        now = utc_now().replace(hour=6, minute=5, second=0, microsecond=0)
        assert task_queue.enqueue_daily_account_sync(db, now=now, sync_hour=6) == 0
        commands = list(
            db.scalars(
                select(ExecutorCommand).where(
                    ExecutorCommand.account_id == account_id,
                    ExecutorCommand.kind == "collect_account",
                )
            )
        )
        assert commands == []


def test_scheduler_tick_reports_queued_work() -> None:
    assert hasattr(task_queue, "run_scheduler_tick")
    with SessionLocal() as db:
        result = task_queue.run_scheduler_tick(db, now=utc_now(), sync_hour=23)
        db.rollback()
    assert set(result) == {"publish_jobs", "account_syncs", "interaction_checks"}
    assert all(isinstance(value, int) for value in result.values())


def test_interaction_scheduler_includes_xiaohongshu_web_messages() -> None:
    assert {platform.value for platform in task_queue.INTERACTION_PLATFORMS} == {
        "douyin", "wechat_channels", "xiaohongshu", "kuaishou",
    }
    assert task_queue.INTERACTION_INTERVAL_MINUTES == 60
    assert task_queue.INTERACTION_JITTER_MINUTES == 5


def test_xiaohongshu_web_message_report_appears_once_in_message_center() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"小红书消息终端-{suffix}"},
        ).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "xiaohongshu", "handle": f"xhs-message-{suffix}",
            "display_name": "小红书消息测试账号", "executor_id": node["id"], "tags": [],
        }).json()
        executor_headers = {
            "X-Executor-Id": node["id"],
            "X-Executor-Token": node["token"],
        }
        existing_message = {
            "platform_message_id": f"xiaohongshu-message-{suffix}",
            "interaction_type": "direct_message",
            "sender_name": "咨询客户",
            "content": "历史消息",
            "platform_url": "https://www.xiaohongshu.com/chat?channel_id=test",
            "occurred_at": "2026-09-16T08:00:00+08:00",
        }
        new_message = {
            **existing_message,
            "platform_message_id": f"xiaohongshu-message-new-{suffix}",
            "content": "请问这个方案多少钱？",
            "occurred_at": "2026-09-16T08:05:00+08:00",
        }

        for messages in ([existing_message], [existing_message, new_message], [existing_message, new_message]):
            with SessionLocal() as db:
                command = ExecutorCommand(
                    executor_id=node["id"], account_id=account["id"],
                    kind="collect_interactions", status="running", payload={"platform": "xiaohongshu"},
                )
                db.add(command)
                db.commit()
                command_id = command.id
            response = client.post(
                f"/api/executors/commands/{command_id}/report",
                headers=executor_headers,
                json={
                    "status": "completed",
                    "result": {"messages": messages, "direct_message_scan_complete": True},
                },
            )
            assert response.status_code == 204, response.text

        items = client.get(
            f"/api/interactions?platform=xiaohongshu&account_id={account['id']}", headers=headers,
        ).json()
        assert len(items) == 1
        assert items[0]["content"] == "请问这个方案多少钱？"
        assert items[0]["is_read"] is False


def test_xiaohongshu_interaction_command_only_requests_private_messages_and_reuses_cursor() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"小红书游标终端-{suffix}"},
        ).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "xiaohongshu", "handle": f"xhs-cursor-{suffix}",
            "display_name": "小红书游标测试账号", "executor_id": node["id"], "tags": [],
        }).json()
        first_command_id = client.post(
            f"/api/accounts/{account['id']}/sync", headers=headers,
        ).json()["command_id"]
        with SessionLocal() as db:
            first_command = db.get(ExecutorCommand, first_command_id)
            assert first_command is not None
            assert first_command.payload["types"] == ["direct_message"]
            assert first_command.payload["conversation_cursors"] == {}
            assert first_command.payload["direct_message_baseline_established"] is False
            assert first_command.payload["conversation_cursor_baseline_established"] is False
            first_command.status = "running"
            db.commit()

        report = client.post(
            f"/api/executors/commands/{first_command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "completed",
                "result": {
                    "messages": [{
                        "platform_message_id": f"xiaohongshu-message-old-{suffix}",
                        "interaction_type": "direct_message",
                        "sender_name": "历史客户",
                        "content": "历史私信",
                        "occurred_at": "2026-09-16T08:00:00+08:00",
                    }],
                    "comment_scan_complete": False,
                    "direct_message_scan_complete": True,
                    "private_message_scope": "xiaohongshu_web_chat",
                    "conversation_cursors": [{
                        "conversation_id": "conversation-1",
                        "latest_marker": "marker-1",
                        "latest_message_id": "native-message-1",
                    }],
                },
            },
        )
        assert report.status_code == 204, report.text

        with SessionLocal() as db:
            cursor = db.get(InteractionConversationCursor, (account["id"], "conversation-1"))
            assert cursor is not None
            assert cursor.latest_marker == "marker-1"
            assert cursor.latest_message_id == "native-message-1"

        second_command_id = client.post(
            f"/api/accounts/{account['id']}/sync", headers=headers,
        ).json()["command_id"]
        with SessionLocal() as db:
            second_command = db.get(ExecutorCommand, second_command_id)
            assert second_command is not None
            assert second_command.payload["direct_message_baseline_established"] is True
            assert second_command.payload["conversation_cursor_baseline_established"] is True
            assert second_command.payload["conversation_cursors"] == {
                "conversation-1": {
                    "latest_marker": "marker-1",
                    "latest_message_id": "native-message-1",
                }
            }


def test_partial_first_xiaohongshu_scan_does_not_advance_baseline_or_cursor() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"小红书部分扫描终端-{suffix}"},
        ).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "xiaohongshu", "handle": f"xhs-partial-{suffix}",
            "display_name": "小红书部分扫描账号", "executor_id": node["id"], "tags": [],
        }).json()
        command_id = client.post(f"/api/accounts/{account['id']}/sync", headers=headers).json()["command_id"]
        with SessionLocal() as db:
            command = db.get(ExecutorCommand, command_id)
            assert command is not None
            command.status = "running"
            db.commit()
        response = client.post(
            f"/api/executors/commands/{command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "partial",
                "result": {
                    "messages": [{
                        "platform_message_id": f"xiaohongshu-message-partial-{suffix}",
                        "interaction_type": "direct_message",
                        "sender_name": "历史客户",
                        "content": "不完整历史私信",
                        "occurred_at": "2026-09-16T08:00:00+08:00",
                    }],
                    "direct_message_scan_complete": False,
                    "private_message_scope": "xiaohongshu_web_chat",
                    "conversation_cursors": [{
                        "conversation_id": "conversation-partial",
                        "latest_marker": "marker-partial",
                    }],
                },
            },
        )
        assert response.status_code == 204, response.text
        assert client.get(
            f"/api/interactions?account_id={account['id']}", headers=headers,
        ).json() == []
        with SessionLocal() as db:
            assert db.get(InteractionBaseline, (account["id"], "direct_messages")) is None
            assert db.get(
                InteractionBaseline, (account["id"], "direct_message_conversations")
            ) is None
            assert db.get(
                InteractionConversationCursor, (account["id"], "conversation-partial")
            ) is None


def test_existing_xiaohongshu_account_rebaselines_native_message_ids_after_upgrade() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"小红书升级基线终端-{suffix}"},
        ).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "xiaohongshu", "handle": f"xhs-upgrade-{suffix}",
            "display_name": "小红书升级基线账号", "executor_id": node["id"], "tags": [],
        }).json()
        with SessionLocal() as db:
            db.add(InteractionBaseline(
                account_id=account["id"], baseline_kind="direct_messages",
            ))
            db.commit()

        executor_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        historical = {
            "platform_message_id": f"xiaohongshu-message-native-old-{suffix}",
            "interaction_type": "direct_message",
            "sender_name": "历史客户",
            "content": "升级前已经存在",
            "occurred_at": "2026-09-16T08:00:00+08:00",
        }

        def report(messages: list[dict], marker: str) -> None:
            with SessionLocal() as db:
                command = ExecutorCommand(
                    executor_id=node["id"], account_id=account["id"],
                    kind="collect_interactions", status="running",
                    payload={"platform": "xiaohongshu"},
                )
                db.add(command)
                db.commit()
                command_id = command.id
            response = client.post(
                f"/api/executors/commands/{command_id}/report",
                headers=executor_headers,
                json={
                    "status": "completed",
                    "result": {
                        "messages": messages,
                        "direct_message_scan_complete": True,
                        "private_message_scope": "xiaohongshu_web_chat",
                        "conversation_cursors": [{
                            "conversation_id": "conversation-upgrade",
                            "latest_marker": marker,
                            "latest_message_id": messages[-1]["platform_message_id"],
                        }],
                    },
                },
            )
            assert response.status_code == 204, response.text

        report([historical], "marker-old")
        assert client.get(
            f"/api/interactions?account_id={account['id']}", headers=headers,
        ).json() == []

        new_message = {
            **historical,
            "platform_message_id": f"xiaohongshu-message-native-new-{suffix}",
            "content": "升级后新私信",
        }
        report([historical, new_message], "marker-new")
        items = client.get(f"/api/interactions?account_id={account['id']}", headers=headers).json()
        assert [item["content"] for item in items] == ["升级后新私信"]


def test_failed_xiaohongshu_message_login_marks_account_login_invalid() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors", headers=headers, json={"name": f"小红书登录失效终端-{suffix}"},
        ).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "xiaohongshu", "handle": f"xhs-login-expired-{suffix}",
            "display_name": "小红书登录失效账号", "executor_id": node["id"], "tags": [],
        }).json()
        with SessionLocal() as db:
            db_account = db.get(PlatformAccount, account["id"])
            assert db_account is not None
            db_account.login_valid = True
            command = ExecutorCommand(
                executor_id=node["id"], account_id=account["id"],
                kind="collect_interactions", status="running", payload={"platform": "xiaohongshu"},
            )
            db.add(command)
            db.commit()
            command_id = command.id

        response = client.post(
            f"/api/executors/commands/{command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "failed",
                "result": {},
                "error_message": "需要人工处理：请先登录小红书网页版",
                "requires_human_reason": "请在执行端 Chrome 登录后重试",
            },
        )

        assert response.status_code == 204, response.text
        assert client.get(f"/api/accounts/{account['id']}", headers=headers).json()["login_valid"] is False


def test_first_douyin_comment_scan_builds_baseline_and_next_scan_only_adds_new_comments() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"评论基线终端-{suffix}"}).json()
        account = client.post("/api/accounts", headers=headers, json={
            "platform": "douyin", "handle": f"comment-baseline-{suffix}",
            "display_name": "评论基线账号", "executor_id": node["id"], "tags": [],
        }).json()

        def report(messages: list[dict]) -> None:
            with SessionLocal() as db:
                command = ExecutorCommand(
                    executor_id=node["id"], account_id=account["id"], kind="collect_interactions",
                    status="running", payload={"platform": "douyin"},
                )
                db.add(command); db.commit(); command_id = command.id
            response = client.post(
                f"/api/executors/commands/{command_id}/report",
                headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
                json={"status": "completed", "result": {"messages": messages, "comment_scan_complete": True}},
            )
            assert response.status_code == 204, response.text

        old_comment = {
            "platform_message_id": "douyin-comment-old", "interaction_type": "comment",
            "sender_name": "老用户", "content": "历史评论", "occurred_at": "2026-07-01T08:00:00Z",
        }
        report([old_comment])
        assert client.get(f"/api/interactions?account_id={account['id']}", headers=headers).json() == []

        new_comment = {
            "platform_message_id": "douyin-comment-new", "interaction_type": "comment",
            "sender_name": "新用户", "content": "刚刚评论", "occurred_at": "2026-07-08T08:00:00Z",
        }
        report([old_comment, new_comment])
        items = client.get(f"/api/interactions?account_id={account['id']}", headers=headers).json()
        assert [(item["platform_message_id"], item["is_read"]) for item in items] == [("douyin-comment-new", False)]


def test_publish_schedule_with_timezone_is_stored_as_utc() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        asset = client.get("/api/assets", headers=headers).json()[0]
        response = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "预约时区归一化",
                "asset_id": asset["id"],
                "account_ids": [account["id"]],
                "scheduled_at": "2099-07-01T14:00:00+08:00",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["scheduled_at"] == "2099-07-01T06:00:00"


def test_failed_account_collection_updates_health_and_login_state() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"健康状态测试终端-{suffix}"},
        ).json()
        account_response = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "xiaohongshu",
                "handle": f"health-{suffix}",
                "display_name": "健康状态测试账号",
                "executor_id": node["id"],
                "tags": [],
            },
        )
        assert account_response.status_code == 201, account_response.text
        account_id = account_response.json()["id"]
        with SessionLocal() as db:
            command = ExecutorCommand(
                executor_id=node["id"], account_id=account_id,
                kind="collect_account", status="running", payload={"platform": "xiaohongshu"},
            )
            db.add(command)
            db.commit()
            command_id = command.id

        reported = client.post(
            f"/api/executors/commands/{command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "failed",
                "error_message": "扫码登录已失效",
                "requires_human_reason": "请运营人员重新扫码登录",
            },
        )
        assert reported.status_code == 204, reported.text

    with SessionLocal() as db:
        account = db.get(PlatformAccount, account_id)
        assert account is not None
        assert account.consecutive_failures == 1
        assert account.health_status.value == "warning"
        assert account.login_valid is False


def test_successful_account_collection_restores_healthy_login_state() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"采集恢复测试终端-{suffix}"},
        ).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "kuaishou",
                "handle": f"recovery-{suffix}",
                "display_name": "采集恢复测试账号",
                "executor_id": node["id"],
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            db_account = db.get(PlatformAccount, account["id"])
            assert db_account is not None
            db_account.consecutive_failures = 2
            db_account.health_status = "warning"
            db_account.login_valid = False
            command = ExecutorCommand(
                executor_id=node["id"], account_id=account["id"],
                kind="collect_account", status="running", payload={"platform": "kuaishou"},
            )
            db.add(command)
            db.add(Video(
                account_id=account["id"],
                platform_video_id="old-non-published-video",
                title="旧的非已发布作品",
                published_at=utc_now(),
                is_published=True,
            ))
            db.commit()
            command_id = command.id

        reported = client.post(
                f"/api/executors/commands/{command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "completed",
                "result": {
                    "metrics": {"followers": 321},
                    "videos": [{
                        "platform_video_id": "video-recovery-1",
                        "title": "采集到的作品",
                        "published_at": "2026-07-01T08:00:00",
                        "plays": 1200,
                        "likes": 80,
                        "comments": 6,
                    }],
                    "raw_payload": {"source": "creator_published_works", "published_catalog_complete": True},
                },
            },
        )
        assert reported.status_code == 204, reported.text

    with SessionLocal() as db:
        recovered = db.get(PlatformAccount, account["id"])
        assert recovered is not None
        assert recovered.consecutive_failures == 0
        assert recovered.health_status.value == "healthy"
        assert recovered.login_valid is True
        video = db.scalar(select(Video).where(Video.platform_video_id == "video-recovery-1"))
        assert video is not None
        assert video.plays == 1200
        stale_video = db.scalar(select(Video).where(Video.platform_video_id == "old-non-published-video"))
        assert stale_video is not None
        assert stale_video.is_published is False


def test_partial_account_collection_saves_metrics_and_keeps_warning_health() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"部分采集终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"partial-{suffix}",
                "display_name": "部分采集账号",
                "executor_id": node["id"],
            },
        ).json()
        with SessionLocal() as db:
            command = ExecutorCommand(
                executor_id=node["id"], account_id=account["id"],
                kind="collect_account", status="running", payload={"platform": "douyin"},
            )
            db.add(command)
            db.commit()
            command_id = command.id

        response = client.post(
            f"/api/executors/commands/{command_id}/report",
            headers={"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]},
            json={
                "status": "partial",
                "result": {
                    "metrics": {"followers": 3442, "plays": 32, "likes": 729, "comments": 0, "published_count": None},
                    "completeness": "partial",
                    "missing_metrics": ["published_count"],
                    "raw_payload": {"metric_scopes": {"plays": "last_7_days"}},
                },
            },
        )
        assert response.status_code == 204, response.text

    with SessionLocal() as db:
        saved = db.get(PlatformAccount, account["id"])
        command = db.get(ExecutorCommand, command_id)
        assert saved.health_status.value == "warning"
        assert saved.login_valid is True
        assert saved.last_synced_at is not None
        assert command.status == "partial"
        assert command.completed_at is not None


def test_dashboard_uses_collected_work_rows_for_recent_video_and_image_play_totals() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "wechat_channels",
                "handle": f"work-rollup-{suffix}",
                "display_name": "作品汇总账号",
            },
        ).json()
        with SessionLocal() as db:
            db_account = db.get(PlatformAccount, account["id"])
            assert db_account is not None
            db_account.health_status = "warning"
            db_account.login_valid = True
            db.add_all([
                Video(
                    account_id=account["id"],
                    platform_video_id=f"video-recent-{suffix}",
                    title="近7日视频",
                    published_at=utc_now() - timedelta(days=2),
                    plays=100,
                    likes=10,
                    comments=1,
                    is_published=True,
                    raw_payload={"raw_payload": {"content_type": "video"}},
                ),
                Video(
                    account_id=account["id"],
                    platform_video_id=f"image-recent-{suffix}",
                    title="近7日图文",
                    published_at=utc_now() - timedelta(days=3),
                    plays=30,
                    likes=4,
                    comments=2,
                    is_published=True,
                    raw_payload={"raw_payload": {"content_type": "image"}},
                ),
                Video(
                    account_id=account["id"],
                    platform_video_id=f"video-month-{suffix}",
                    title="近30日视频",
                    published_at=utc_now() - timedelta(days=12),
                    plays=70,
                    likes=7,
                    comments=1,
                    is_published=True,
                    raw_payload={"raw_payload": {"content_type": "video"}},
                ),
                Video(
                    account_id=account["id"],
                    platform_video_id=f"video-old-{suffix}",
                    title="30日前视频",
                    published_at=utc_now() - timedelta(days=40),
                    plays=999,
                    likes=99,
                    comments=9,
                    is_published=True,
                    raw_payload={"raw_payload": {"content_type": "video"}},
                ),
            ])
            db.commit()

        seven = client.get(f"/api/dashboard?days=7&account_id={account['id']}", headers=headers)
        assert seven.status_code == 200, seven.text
        seven_payload = seven.json()
        seven_stats = {item["key"]: item for item in seven_payload["stats"]}
        assert seven_stats["videoPlays"]["value"] == 100
        assert seven_stats["imagePlays"]["value"] == 30
        assert seven_stats["likes"]["value"] == 14
        assert seven_stats["comments"]["value"] == 3
        wechat_summary = next(item for item in seven_payload["platforms"] if item["platform"] == "wechat_channels")
        assert wechat_summary["video_plays"] == 100
        assert wechat_summary["image_plays"] == 30
        assert seven_payload["account_health"][0]["health_status"] == "healthy"

        thirty = client.get(f"/api/dashboard?days=30&account_id={account['id']}", headers=headers)
        assert thirty.status_code == 200, thirty.text
        thirty_stats = {item["key"]: item for item in thirty.json()["stats"]}
        assert thirty_stats["videoPlays"]["value"] == 170
        assert thirty_stats["imagePlays"]["value"] == 30


def test_manual_sync_reuses_active_command_and_exposes_status() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"同步去重终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"dedupe-sync-{suffix}",
                "display_name": "同步去重账号",
                "executor_id": node["id"],
            },
        ).json()

        first = client.post(f"/api/accounts/{account['id']}/sync", headers=headers)
        second = client.post(f"/api/accounts/{account['id']}/sync", headers=headers)

        assert first.status_code == 202
        assert second.status_code == 202
        assert second.json()["command_id"] == first.json()["command_id"]
        assert second.json()["reused"] is True
        status = client.get(f"/api/executors/commands/{first.json()['command_id']}", headers=headers)
        assert status.status_code == 200
        assert status.json()["status"] == "queued"


def test_account_login_request_queues_human_login_command() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        suffix = uuid4().hex
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"login-unbound-{suffix}",
                "display_name": "登录未绑定账号",
                "tags": [],
            },
        ).json()
        response = client.post(f"/api/accounts/{account['id']}/login", headers=headers)
        assert response.status_code == 409, response.text
        assert "绑定执行终端" in response.json()["detail"]


def test_operator_can_confirm_manual_account_login() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"人工登录确认终端-{uuid4().hex}"},
        ).json()
        executor_headers = {
            "X-Executor-Id": node["id"],
            "X-Executor-Token": node["token"],
        }
        heartbeat = client.post(
            "/api/executors/heartbeat",
            headers=executor_headers,
            json={"hostname": "MANUAL-PC", "capabilities": ["open_login", "manual_chrome"]},
        )
        assert heartbeat.status_code == 200
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"manual-login-{uuid4().hex}",
                "display_name": "人工确认登录账号",
                "executor_id": node["id"],
                "tags": [],
            },
        ).json()
        login = client.post(f"/api/accounts/{account['id']}/login", headers=headers)
        assert login.status_code == 202
        claimed = client.post("/api/executors/commands/claim", headers=executor_headers).json()
        assert claimed["id"] == login.json()["command_id"]
        waiting = client.post(
            f"/api/executors/commands/{claimed['id']}/report",
            headers=executor_headers,
            json={
                "status": "waiting_human",
                "result": {"browser_mode": "manual"},
                "requires_human_reason": "请人工登录",
            },
        )
        assert waiting.status_code == 204

        with SessionLocal() as db:
            older_waiting = ExecutorCommand(
                executor_id=node["id"],
                account_id=account["id"],
                kind="open_login",
                status="waiting_human",
            )
            db.add(older_waiting)
            db.commit()
            older_waiting_id = older_waiting.id

        confirmed = client.post(f"/api/accounts/{account['id']}/confirm-login", headers=headers)

        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["login_valid"] is True
        with SessionLocal() as db:
            command = db.get(ExecutorCommand, claimed["id"])
            assert command is not None
            assert command.status == "completed"
            assert db.get(ExecutorCommand, older_waiting_id).status == "completed"


def test_scheduler_does_not_enqueue_account_metric_sync() -> None:
    handle = f"timezone-sync-{uuid4().hex}"
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "wechat_channels",
                "handle": handle,
                "display_name": "时区同步测试账号",
                "tags": [],
            },
        ).json()

    with SessionLocal() as db:
        utc_clock = utc_now().replace(hour=22, minute=5, second=0, microsecond=0)
        local_clock = utc_clock.replace(hour=6)
        task_queue.run_scheduler_tick(
            db,
            now=utc_clock,
            local_now=local_clock,
            sync_hour=6,
        )
        db.commit()
        command = db.scalar(
            select(ExecutorCommand).where(
                ExecutorCommand.account_id == account["id"],
                ExecutorCommand.kind == "collect_account",
            )
        )
        assert command is None


def test_publish_confirmation_records_platform_url() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.get("/api/accounts", headers=headers).json()[0]
        asset = client.get("/api/assets", headers=headers).json()[0]
        task = client.post(
            "/api/tasks",
            headers=headers,
            json={
                "name": "确认发布链接",
                "asset_id": asset["id"],
                "account_ids": [account["id"]],
            },
        ).json()
        job_id = task["jobs"][0]["id"]
        with SessionLocal() as db:
            job = db.get(PublishJob, job_id)
            assert job is not None
            job.status = JobStatus.waiting_confirmation
            db.commit()

        platform_url = "https://example.com/published/video-123"
        confirmed = client.post(
            f"/api/tasks/{task['id']}/jobs/{job_id}/confirm",
            headers=headers,
            json={"platform_url": platform_url},
        )
        assert confirmed.status_code == 200, confirmed.text
        confirmed_job = next(item for item in confirmed.json()["jobs"] if item["id"] == job_id)
        assert confirmed_job["platform_url"] == platform_url


def test_executor_binding_requires_online_node_and_routes_command() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"bound-{suffix}",
                "display_name": "终端绑定测试账号",
                "tags": [],
            },
        ).json()
        node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"绑定终端-{suffix}"},
        ).json()
        other_node = client.post(
            "/api/executors",
            headers=headers,
            json={"name": f"其他终端-{suffix}"},
        ).json()

        bound = client.post(
            f"/api/accounts/{account['id']}/executor",
            headers=headers,
            json={"executor_id": node["id"]},
        )
        assert bound.status_code == 200, bound.text
        assert bound.json()["executor_id"] == node["id"]

        offline_login = client.post(f"/api/accounts/{account['id']}/login", headers=headers)
        assert offline_login.status_code == 409
        assert "离线" in offline_login.json()["detail"]

        node_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        other_headers = {"X-Executor-Id": other_node["id"], "X-Executor-Token": other_node["token"]}
        for executor_headers in (node_headers, other_headers):
            heartbeat = client.post(
                "/api/executors/heartbeat",
                headers=executor_headers,
                json={"hostname": "TEST-PC", "capabilities": ["open_login", "collect_account"]},
            )
            assert heartbeat.status_code == 200

        login = client.post(f"/api/accounts/{account['id']}/login", headers=headers)
        assert login.status_code == 202, login.text
        assert login.json()["stage"] == "queued"

        assert client.post("/api/executors/commands/claim", headers=other_headers).json() is None
        claimed = client.post("/api/executors/commands/claim", headers=node_headers)
        assert claimed.status_code == 200
        assert claimed.json()["id"] == login.json()["command_id"]


def test_schema_compatibility_adds_executor_binding_to_legacy_database(tmp_path: Path) -> None:
    legacy_engine = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with legacy_engine.begin() as connection:
        connection.execute(text("CREATE TABLE platform_accounts (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE executor_commands (id VARCHAR(36) PRIMARY KEY)"))

    assert hasattr(database, "ensure_schema_compatibility")
    database.ensure_schema_compatibility(legacy_engine)

    columns = {column["name"] for column in inspect(legacy_engine).get_columns("platform_accounts")}
    assert "executor_id" in columns
    command_columns = {column["name"] for column in inspect(legacy_engine).get_columns("executor_commands")}
    assert "requires_human_reason" in command_columns


def test_executor_command_can_be_listed_cancelled_retried_and_report_waiting_human() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"队列终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "xiaohongshu",
                "handle": f"queue-{suffix}",
                "display_name": "队列测试账号",
                "executor_id": node["id"],
                "tags": [],
            },
        ).json()
        command_id = client.post(f"/api/accounts/{account['id']}/sync", headers=headers).json()["command_id"]

        listed = client.get("/api/executors/commands?limit=200", headers=headers)
        assert listed.status_code == 200, listed.text
        command = next(item for item in listed.json() if item["id"] == command_id)
        assert command["status"] == "queued"
        assert command["account_name"] == "队列测试账号"
        assert command["executor_name"] == node["name"]

        cancelled = client.post(f"/api/executors/commands/{command_id}/cancel", headers=headers)
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "cancelled"

        retried = client.post(f"/api/executors/commands/{command_id}/retry", headers=headers)
        assert retried.status_code == 201, retried.text
        assert retried.json()["status"] == "queued"
        retry_id = retried.json()["id"]

        node_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        client.post(
            "/api/executors/heartbeat",
            headers=node_headers,
            json={"hostname": "QUEUE-PC", "capabilities": ["collect_account"]},
        )
        claimed = client.post("/api/executors/commands/claim", headers=node_headers).json()
        assert claimed["id"] == retry_id
        report = client.post(
            f"/api/executors/commands/{retry_id}/report",
            headers=node_headers,
            json={"status": "waiting_human", "requires_human_reason": "Chrome 已打开，等待扫码"},
        )
        assert report.status_code == 204, report.text

        refreshed = client.get("/api/executors/commands?limit=200", headers=headers).json()
        waiting = next(item for item in refreshed if item["id"] == retry_id)
        assert waiting["status"] == "waiting_human"

        cancelled_waiting = client.post(f"/api/executors/commands/{retry_id}/cancel", headers=headers)
        assert cancelled_waiting.status_code == 200, cancelled_waiting.text
        assert cancelled_waiting.json()["status"] == "cancelled"
        assert waiting["requires_human_reason"] == "Chrome 已打开，等待扫码"


def test_disabled_executor_pending_commands_can_be_cancelled_in_bulk() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"bulk-cancel-{suffix}"}).json()
        with SessionLocal() as db:
            queued = ExecutorCommand(executor_id=node["id"], kind="collect_account", status="queued")
            waiting = ExecutorCommand(executor_id=node["id"], kind="open_login", status="waiting_human")
            running = ExecutorCommand(executor_id=node["id"], kind="collect_account", status="running")
            completed = ExecutorCommand(executor_id=node["id"], kind="collect_account", status="completed")
            db.add_all([queued, waiting, running, completed])
            db.commit()
            queued_id, waiting_id, running_id, completed_id = queued.id, waiting.id, running.id, completed.id

        client.post(f"/api/executors/{node['id']}/disable", headers=headers)
        response = client.post(f"/api/executors/{node['id']}/commands/cancel-pending", headers=headers)

        assert response.status_code == 200, response.text
        assert response.json()["cancelled_count"] == 3
        with SessionLocal() as db:
            assert db.get(ExecutorCommand, queued_id).status == "cancelled"
            assert db.get(ExecutorCommand, waiting_id).status == "cancelled"
            assert db.get(ExecutorCommand, running_id).status == "cancelled"
            assert db.get(ExecutorCommand, completed_id).status == "completed"

        removed = client.delete(f"/api/executors/{node['id']}", headers=headers)
        assert removed.status_code == 204, removed.text


def test_collection_schedule_is_visual_config_and_supports_multiple_times() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        current = client.get("/api/settings/collection-schedule", headers=headers)
        assert current.status_code == 200, current.text
        assert current.json()["times"] == ["06:00"]

        saved = client.put(
            "/api/settings/collection-schedule",
            headers=headers,
            json={"enabled": True, "timezone": "Asia/Shanghai", "times": ["06:30", "14:15"]},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["times"] == ["06:30", "14:15"]
        assert saved.json()["next_run_at"] is not None

        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "kuaishou",
                "handle": f"multi-schedule-{suffix}",
                "display_name": "多时段采集账号",
                "tags": [],
            },
        ).json()

    with SessionLocal() as db:
        local_clock = utc_now().replace(hour=14, minute=16, second=0, microsecond=0)
        first_count = task_queue.enqueue_daily_account_sync(
            db,
            now=local_clock,
            schedule_times=["06:30", "14:15"],
        )
        db.commit()
        assert first_count == 0
        command = db.scalar(
            select(ExecutorCommand).where(
                ExecutorCommand.account_id == account["id"],
                ExecutorCommand.kind == "collect_account",
            )
        )
        assert command is None

        task_queue.enqueue_daily_account_sync(
            db,
            now=local_clock + timedelta(minutes=5),
            schedule_times=["06:30", "14:15"],
        )
        db.commit()
        commands = list(
            db.scalars(
                select(ExecutorCommand).where(
                    ExecutorCommand.account_id == account["id"],
                    ExecutorCommand.kind == "collect_account",
                )
            )
        )
        assert commands == []


def test_runtime_status_exposes_demo_data_mode() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        response = client.get("/api/settings/runtime", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["data_mode"] == "demo"
        assert response.json()["seed_demo_data"] is True


def test_manual_sync_rejects_account_without_executor() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"unbound-sync-{suffix}",
                "display_name": "未绑定同步账号",
                "tags": [],
            },
        ).json()

        response = client.post(f"/api/accounts/{account['id']}/sync", headers=headers)

        assert response.status_code == 409
        assert "绑定" in response.json()["detail"]


def test_queued_login_command_moves_to_current_account_executor() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        old_node = client.post("/api/executors", headers=headers, json={"name": f"旧终端-{suffix}"}).json()
        new_node = client.post("/api/executors", headers=headers, json={"name": f"新终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"move-login-{suffix}",
                "display_name": "迁移登录账号",
                "executor_id": old_node["id"],
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            command = ExecutorCommand(
                executor_id=old_node["id"],
                account_id=account["id"],
                kind="open_login",
                payload={"platform": "douyin", "account_id": account["id"]},
            )
            db.add(command)
            db.commit()
            command_id = command.id

        client.post(
            f"/api/accounts/{account['id']}/executor",
            headers=headers,
            json={"executor_id": new_node["id"]},
        )
        new_headers = {"X-Executor-Id": new_node["id"], "X-Executor-Token": new_node["token"]}
        client.post(
            "/api/executors/heartbeat",
            headers=new_headers,
            json={"hostname": "NEW-PC", "capabilities": ["open_login"]},
        )

        response = client.post(f"/api/accounts/{account['id']}/login", headers=headers)

        assert response.status_code == 202, response.text
        assert response.json()["command_id"] == command_id
        claimed = client.post("/api/executors/commands/claim", headers=new_headers)
        assert claimed.json()["id"] == command_id


def test_retry_routes_command_to_accounts_current_executor() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        old_node = client.post("/api/executors", headers=headers, json={"name": f"重试旧终端-{suffix}"}).json()
        new_node = client.post("/api/executors", headers=headers, json={"name": f"重试新终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "kuaishou",
                "handle": f"retry-route-{suffix}",
                "display_name": "重试路由账号",
                "executor_id": new_node["id"],
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            command = ExecutorCommand(
                executor_id=old_node["id"],
                account_id=account["id"],
                kind="collect_account",
                status="failed",
                payload={"platform": "kuaishou", "account_id": account["id"]},
            )
            db.add(command)
            db.commit()
            command_id = command.id

        response = client.post(f"/api/executors/commands/{command_id}/retry", headers=headers)

        assert response.status_code == 201, response.text
        assert response.json()["executor_id"] == new_node["id"]


def test_executor_token_can_be_rotated_and_node_can_be_disabled() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"令牌终端-{suffix}"}).json()
        old_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}

        rotated = client.post(f"/api/executors/{node['id']}/token/reset", headers=headers)
        assert rotated.status_code == 200, rotated.text
        assert rotated.json()["token"] != node["token"]
        assert client.post(
            "/api/executors/heartbeat",
            headers=old_headers,
            json={"hostname": "OLD", "capabilities": []},
        ).status_code == 401

        new_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": rotated.json()["token"]}
        assert client.post(
            "/api/executors/heartbeat",
            headers=new_headers,
            json={"hostname": "NEW", "capabilities": []},
        ).status_code == 200

        disabled = client.post(f"/api/executors/{node['id']}/disable", headers=headers)
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["enabled"] is False
        assert client.post(
            "/api/executors/heartbeat",
            headers=new_headers,
            json={"hostname": "NEW", "capabilities": []},
        ).status_code == 401

        enabled = client.post(f"/api/executors/{node['id']}/enable", headers=headers)
        assert enabled.status_code == 200, enabled.text
        assert enabled.json()["enabled"] is True


def test_claim_marks_abandoned_running_command_failed() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"恢复终端-{suffix}"}).json()
        node_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        with SessionLocal() as db:
            stale = ExecutorCommand(
                executor_id=node["id"],
                kind="collect_account",
                status="running",
                claimed_at=utc_now() - timedelta(hours=1),
            )
            queued = ExecutorCommand(executor_id=node["id"], kind="open_login")
            db.add_all([stale, queued])
            db.commit()
            stale_id, queued_id = stale.id, queued.id

        claimed = client.post("/api/executors/commands/claim", headers=node_headers)
        assert claimed.status_code == 200, claimed.text
        assert claimed.json()["id"] == queued_id
        commands = client.get("/api/executors/commands?limit=200", headers=headers).json()
        abandoned = next(item for item in commands if item["id"] == stale_id)
        assert abandoned["status"] == "failed"
        assert "超时" in abandoned["error_message"]


def test_binding_account_assigns_existing_queued_commands() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"补绑终端-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "wechat_channels",
                "handle": f"late-bind-{suffix}",
                "display_name": "后绑定账号",
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            command = ExecutorCommand(account_id=account["id"], kind="collect_account")
            db.add(command)
            db.commit()
            command_id = command.id

        client.post(
            f"/api/accounts/{account['id']}/executor",
            headers=headers,
            json={"executor_id": node["id"]},
        )
        commands = client.get("/api/executors/commands?limit=200", headers=headers).json()
        assigned = next(item for item in commands if item["id"] == command_id)
        assert assigned["executor_id"] == node["id"]


def test_video_list_only_shows_published_and_refresh_is_disabled() -> None:
    suffix = uuid4().hex
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"video-refresh-{suffix}"}).json()
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "douyin",
                "handle": f"video-refresh-{suffix}",
                "display_name": "单条刷新测试账号",
                "executor_id": node["id"],
                "tags": [],
            },
        ).json()
        with SessionLocal() as db:
            published = Video(
                account_id=account["id"],
                platform_video_id=f"published-{suffix}",
                title="已发布作品",
                published_at=utc_now(),
                plays=10,
                likes=1,
                comments=0,
                is_published=True,
            )
            hidden = Video(
                account_id=account["id"],
                platform_video_id=f"hidden-{suffix}",
                title="隐藏作品",
                published_at=utc_now(),
                is_published=False,
            )
            db.add_all([published, hidden])
            db.commit()
            published_id = published.id

        listed = client.get("/api/videos?limit=500", headers=headers).json()
        ids = {item["id"] for item in listed}
        assert published_id in ids
        assert all(item["title"] != "隐藏作品" for item in listed)

        refresh = client.post(f"/api/videos/{published_id}/refresh", headers=headers)
        assert refresh.status_code == 409, refresh.text
        assert "视频数据监控已关闭" in refresh.json()["detail"]
        refreshed = next(item for item in client.get("/api/videos?limit=500", headers=headers).json() if item["id"] == published_id)
        assert (refreshed["plays"], refreshed["likes"], refreshed["comments"]) == (10, 1, 0)


def test_delete_publish_task_cleans_jobs_and_executor_commands() -> None:
    with TestClient(app) as client:
        headers = auth_headers(client)
        asset = client.get("/api/assets", headers=headers).json()[0]
        account = client.get("/api/accounts", headers=headers).json()[0]
        task = client.post(
            "/api/tasks",
            headers=headers,
            json={"name": "可删除发布任务", "asset_id": asset["id"], "account_ids": [account["id"]]},
        ).json()
        job_id = task["jobs"][0]["id"]

        deleted = client.delete(f"/api/tasks/{task['id']}", headers=headers)

        assert deleted.status_code == 204, deleted.text
        assert all(item["id"] != task["id"] for item in client.get("/api/tasks", headers=headers).json())

    with SessionLocal() as db:
        assert db.get(PublishTask, task["id"]) is None
        assert db.get(PublishJob, job_id) is None
        assert db.scalar(select(ExecutorCommand.id).where(ExecutorCommand.publish_job_id == job_id)) is None


def test_matrix_assets_encrypt_sensitive_fields_and_build_overview() -> None:
    suffix = uuid4().hex[:8]
    phone_number = f"139{suffix[:4]}6201"
    document_number = f"22010219900101{suffix[:4]}"
    serial_number = f"SERIAL-{suffix}"
    imei = f"860001{suffix[:8]}"
    with TestClient(app) as client:
        headers = auth_headers(client)
        talent = client.post(
            "/api/matrix-assets/talents",
            headers=headers,
            json={"code": f"IP-{suffix}", "name": f"测试达人{suffix}", "aliases": [f"别名{suffix}"], "owner_name": "测试负责人"},
        )
        assert talent.status_code == 201, talent.text
        phone = client.post(
            "/api/matrix-assets/phones",
            headers=headers,
            json={"label": "测试主号", "number": phone_number, "carrier": "中国移动", "status": "active"},
        )
        assert phone.status_code == 201, phone.text
        identity = client.post(
            "/api/matrix-assets/identities",
            headers=headers,
            json={"label": "测试实名", "subject_type": "personal", "name": "测试姓名", "document_type": "prc_id", "document_number": document_number},
        )
        assert identity.status_code == 201, identity.text
        device = client.post(
            "/api/matrix-assets/devices",
            headers=headers,
            json={"asset_code": f"MOB-{suffix}", "brand": "Apple", "model": "iPhone 15 Pro", "serial_number": serial_number, "imei": imei},
        )
        assert device.status_code == 201, device.text

        account = client.get("/api/accounts", headers=headers).json()[0]
        assert client.post(f"/api/matrix-assets/accounts/{account['id']}/talent/{talent.json()['id']}", headers=headers).status_code == 204
        assert client.post(f"/api/matrix-assets/accounts/{account['id']}/phone", headers=headers, json={"asset_id": phone.json()["id"]}).status_code == 204
        assert client.post(f"/api/matrix-assets/accounts/{account['id']}/identity", headers=headers, json={"asset_id": identity.json()["id"]}).status_code == 204
        assert client.post(f"/api/matrix-assets/accounts/{account['id']}/devices", headers=headers, json={"asset_id": device.json()["id"]}).status_code == 204

        overview = client.get("/api/matrix-assets/overview", headers=headers)
        assert overview.status_code == 200, overview.text
        matrix = next(item for item in overview.json()["talents"] if item["id"] == talent.json()["id"])
        assert matrix["accounts"][0]["phone"]["masked_number"].endswith("6201")
        assert matrix["accounts"][0]["identity"]["masked_name"] != "测试姓名"
        assert matrix["device_count"] == 1
        assert matrix["device"]["asset_code"] == f"MOB-{suffix}"
        history = client.get(f"/api/matrix-assets/accounts/{account['id']}/binding-history", headers=headers)
        assert history.status_code == 200, history.text
        assert {item["kind"] for item in history.json()["items"]} == {"phone", "identity", "device"}

        revealed = client.post(f"/api/matrix-assets/reveal/identity/{identity.json()['id']}", headers=headers)
        assert revealed.status_code == 200
        assert revealed.json()["fields"]["document_number"] == document_number

    with SessionLocal() as db:
        raw_phone = db.get(PhoneAsset, phone.json()["id"])
        raw_identity = db.get(IdentityAsset, identity.json()["id"])
        raw_device = db.get(MobileDevice, device.json()["id"])
        assert phone_number not in raw_phone.number_encrypted
        assert document_number not in raw_identity.document_number_encrypted
        assert "测试姓名" not in raw_identity.name_encrypted
        assert serial_number not in raw_device.serial_encrypted
        assert imei not in raw_device.imei_encrypted
        assert db.scalar(select(AuditLog).where(AuditLog.action == "matrix.sensitive.reveal", AuditLog.resource_id == identity.json()["id"]))


def test_matrix_asset_completion_saves_while_executor_is_offline() -> None:
    suffix = str(uuid4().int % 100_000_000).zfill(8)
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"离线资产终端-{suffix}"})
        assert node.status_code == 201, node.text
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={
                "platform": "xiaohongshu",
                "handle": f"offline-assets-{suffix}",
                "display_name": f"离线保存账号{suffix}",
                "executor_id": node.json()["id"],
            },
        )
        assert account.status_code == 201, account.text
        phone = client.post(
            "/api/matrix-assets/phones",
            headers=headers,
            json={"label": "离线保存手机号", "number": f"139{suffix}", "status": "active"},
        ).json()
        identity = client.post(
            "/api/matrix-assets/identities",
            headers=headers,
            json={
                "label": "离线保存实名",
                "subject_type": "personal",
                "name": "离线保存测试人",
                "document_type": "prc_id",
                "document_number": f"22010219900101{suffix[:4]}",
            },
        ).json()
        device = client.post(
            "/api/matrix-assets/devices",
            headers=headers,
            json={"asset_code": f"OFFLINE-MOB-{suffix}", "brand": "Apple", "model": "iPhone", "custodian": "测试负责人"},
        ).json()
        talent = client.post(
            "/api/matrix-assets/talents",
            headers=headers,
            json={"code": f"OFFLINE-IP-{suffix}", "name": f"离线保存IP{suffix}", "owner_name": "测试负责人"},
        ).json()
        assert client.post(
            f"/api/matrix-assets/accounts/{account.json()['id']}/talent/{talent['id']}",
            headers=headers,
        ).status_code == 204

        saved = client.put(
            f"/api/matrix-assets/accounts/{account.json()['id']}/assets",
            headers=headers,
            json={"phone_id": phone["id"], "identity_id": identity["id"]},
        )
        assert saved.status_code == 204, saved.text
        assigned = client.put(
            f"/api/matrix-assets/talents/{talent['id']}/device",
            headers=headers,
            json={"device_id": device["id"]},
        )
        assert assigned.status_code == 204, assigned.text

        overview = client.get("/api/matrix-assets/overview", headers=headers).json()
        completed_talent = next(item for item in overview["talents"] if item["id"] == talent["id"])
        completed = completed_talent["accounts"][0]
        assert completed["phone"]["id"] == phone["id"]
        assert completed["identity"]["id"] == identity["id"]
        assert completed_talent["device"]["id"] == device["id"]
        assert completed["executor_status"] == "offline"
        assert client.post(f"/api/matrix-assets/accounts/{account.json()['id']}/inspect-login", headers=headers).status_code == 409

    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(
            AuditLog.action == "matrix.account.assets.save",
            AuditLog.resource_id == account.json()["id"],
        ))


def test_one_ip_has_one_current_device_and_device_can_host_multiple_ips() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        headers = auth_headers(client)
        talents = [
            client.post(
                "/api/matrix-assets/talents",
                headers=headers,
                json={"code": f"DEVICE-IP-{index}-{suffix}", "name": f"设备关系IP{index}-{suffix}"},
            ).json()
            for index in (1, 2)
        ]
        devices = [
            client.post(
                "/api/matrix-assets/devices",
                headers=headers,
                json={"asset_code": f"REL-MOB-{index}-{suffix}", "brand": "Apple", "model": f"iPhone {index}"},
            ).json()
            for index in (1, 2)
        ]

        for talent in talents:
            assigned = client.put(
                f"/api/matrix-assets/talents/{talent['id']}/device",
                headers=headers,
                json={"device_id": devices[0]["id"]},
            )
            assert assigned.status_code == 204, assigned.text

        shared_device = next(
            item for item in client.get("/api/matrix-assets/devices", headers=headers).json()
            if item["id"] == devices[0]["id"]
        )
        assert shared_device["active_talent_count"] == 2

        replaced = client.put(
            f"/api/matrix-assets/talents/{talents[0]['id']}/device",
            headers=headers,
            json={"device_id": devices[1]["id"]},
        )
        assert replaced.status_code == 204, replaced.text
        overview = client.get("/api/matrix-assets/overview", headers=headers).json()
        matrix = {item["id"]: item for item in overview["talents"]}
        assert matrix[talents[0]["id"]]["device"]["id"] == devices[1]["id"]
        assert matrix[talents[1]["id"]]["device"]["id"] == devices[0]["id"]

    with SessionLocal() as db:
        bindings = list(db.scalars(select(TalentDeviceBinding).where(
            TalentDeviceBinding.talent_id.in_([item["id"] for item in talents])
        )))
        assert len(bindings) == 2
        assert len({item.talent_id for item in bindings}) == 2
        assert db.scalar(select(AuditLog).where(
            AuditLog.action == "matrix.talent.device.assign",
            AuditLog.resource_id == talents[0]["id"],
        ))


def test_matrix_device_backfill_promotes_latest_account_binding() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app):
        with SessionLocal() as db:
            talent = TalentProfile(code=f"BACKFILL-{suffix}", name=f"回填IP{suffix}")
            account = PlatformAccount(
                platform="douyin",
                handle=f"backfill-{suffix}",
                display_name=f"回填账号{suffix}",
            )
            older_device = MobileDevice(asset_code=f"BACKFILL-OLD-{suffix}")
            latest_device = MobileDevice(asset_code=f"BACKFILL-NEW-{suffix}")
            db.add_all([talent, account, older_device, latest_device])
            db.flush()
            db.add(TalentAccountBinding(account_id=account.id, talent_id=talent.id))
            db.add_all([
                AccountDeviceBinding(
                    account_id=account.id,
                    device_id=older_device.id,
                    last_seen_at=utc_now() - timedelta(days=1),
                ),
                AccountDeviceBinding(
                    account_id=account.id,
                    device_id=latest_device.id,
                    last_seen_at=utc_now(),
                ),
            ])
            db.commit()
            talent_id = talent.id
            latest_device_id = latest_device.id

        database.ensure_schema_compatibility(database.engine)

        with SessionLocal() as db:
            promoted = db.get(TalentDeviceBinding, talent_id)
            assert promoted
            assert promoted.device_id == latest_device_id


def test_matrix_asset_suggestions_require_human_confirmation() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        headers = auth_headers(client)
        accounts = client.get("/api/matrix-assets/overview", headers=headers).json()["unassigned_accounts"]
        assert accounts
        account = accounts[0]
        talent = client.post(
            "/api/matrix-assets/talents",
            headers=headers,
            json={"code": f"MATCH-{suffix}", "name": account["display_name"], "aliases": []},
        ).json()
        suggestions = client.post("/api/matrix-assets/suggestions/refresh", headers=headers)
        assert suggestions.status_code == 200, suggestions.text
        suggestion = next(item for item in suggestions.json() if item["account_id"] == account["id"] and item["talent_id"] == talent["id"])
        with SessionLocal() as db:
            assert db.get(TalentAccountBinding, account["id"]) is None
        confirmed = client.post(f"/api/matrix-assets/suggestions/{suggestion['id']}/confirm", headers=headers, json={})
        assert confirmed.status_code == 204, confirmed.text
        with SessionLocal() as db:
            assert db.get(TalentAccountBinding, account["id"]).talent_id == talent["id"]


def test_matrix_asset_excel_import_is_validated_before_commit() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        headers = auth_headers(client)
        template = client.get("/api/matrix-assets/import-template", headers=headers)
        assert template.status_code == 200
        workbook = load_workbook(BytesIO(template.content))
        workbook["达人档案"].append([f"XLS-{suffix}", f"导入达人{suffix}", "", "导入负责人", ""])
        workbook["手机号"].append(["导入号码", f"138{suffix[:4]}8899", "中国联通", "基础套餐", "在用", None, ""])
        workbook["实名主体"].append(["导入实名", "个人", "导入姓名", "身份证", f"22010219920202{suffix[:4]}", "", "", "在用", ""])
        workbook["移动设备"].append([f"XLS-MOB-{suffix}", "Huawei", "Mate 60 Pro", "HarmonyOS", "4", f"SN-{suffix}", f"860009{suffix[:8]}", "导入负责人", "在用", ""])
        output = BytesIO()
        workbook.save(output)
        validation = client.post(
            "/api/matrix-assets/import/validate",
            headers=headers,
            files={"file": ("matrix-assets.xlsx", output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert validation.status_code == 200, validation.text
        assert validation.json()["errors"] == []
        assert validation.json()["valid_rows"] == 4
        committed = client.post(f"/api/matrix-assets/import/{validation.json()['token']}/commit", headers=headers)
        assert committed.status_code == 200, committed.text
        assert any(item["code"] == f"XLS-{suffix}" for item in client.get("/api/matrix-assets/talents", headers=headers).json())


def test_matrix_sensitive_reveal_is_denied_to_viewer() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        admin_headers = auth_headers(client)
        phone = client.post(
            "/api/matrix-assets/phones",
            headers=admin_headers,
            json={"label": "权限测试", "number": f"137{suffix[:4]}1122", "status": "active"},
        ).json()
        created = client.post(
            "/api/users",
            headers=admin_headers,
            json={"username": f"viewer-{suffix}", "password": "viewer-password-123", "display_name": "只读用户", "role": "viewer"},
        )
        assert created.status_code == 201, created.text
        login_response = client.post("/api/auth/login", data={"username": f"viewer-{suffix}", "password": "viewer-password-123"})
        viewer_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}
        assert client.get("/api/matrix-assets/phones", headers=viewer_headers).status_code == 200
        assert client.post(f"/api/matrix-assets/reveal/phone/{phone['id']}", headers=viewer_headers).status_code == 403
        assert client.post("/api/matrix-assets/talents", headers=viewer_headers, json={"code": "DENIED", "name": "无权限"}).status_code == 403


def test_login_identity_observation_is_compared_and_human_confirmed() -> None:
    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        headers = auth_headers(client)
        node = client.post("/api/executors", headers=headers, json={"name": f"身份核验终端-{suffix}"}).json()
        node_headers = {"X-Executor-Id": node["id"], "X-Executor-Token": node["token"]}
        client.post(
            "/api/executors/heartbeat",
            headers=node_headers,
            json={"hostname": "IDENTITY-PC", "version": "0.1.0", "capabilities": ["inspect_login_identity"]},
        )
        account = client.post(
            "/api/accounts",
            headers=headers,
            json={"platform": "douyin", "handle": f"matrix-{suffix}", "display_name": f"核验达人{suffix}", "executor_id": node["id"]},
        ).json()
        inspection = client.post(f"/api/matrix-assets/accounts/{account['id']}/inspect-login", headers=headers)
        assert inspection.status_code == 202, inspection.text
        claimed = client.post("/api/executors/commands/claim", headers=node_headers).json()
        assert claimed["id"] == inspection.json()["command_id"]
        reported = client.post(
            f"/api/executors/commands/{claimed['id']}/report",
            headers=node_headers,
            json={
                "status": "completed",
                "result": {"identity": {"display_name": account["display_name"], "handle": account["handle"], "page_url": "https://creator.douyin.com/", "source": "creator_web_visible_profile"}},
            },
        )
        assert reported.status_code == 204, reported.text
        observations = client.get(f"/api/matrix-assets/accounts/{account['id']}/login-observations", headers=headers).json()
        assert observations[0]["auto_status"] == "matched"
        assert observations[0]["review_status"] == "pending"
        reviewed = client.post(
            f"/api/matrix-assets/login-observations/{observations[0]['id']}/review",
            headers=headers,
            json={"decision": "confirmed_match"},
        )
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["review_status"] == "confirmed_match"
