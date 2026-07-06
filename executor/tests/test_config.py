import json

import pytest

import agent.config as executor_config
from agent.diagnostics import diagnose_startup
from agent.main import poll_delay


def test_executor_config_round_trip_and_environment_override(tmp_path, monkeypatch) -> None:
    assert hasattr(executor_config, "save_executor_config")
    assert hasattr(executor_config, "load_executor_settings")
    config_path = tmp_path / "config.json"
    executor_config.save_executor_config(
        config_path,
        {
            "executor_api_url": "http://192.168.1.20:8123/api",
            "executor_id": "node-id",
            "executor_token": "local-secret-token",
            "executor_name": "运营电脑-01",
        },
    )
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    assert "executor_token" not in raw
    assert raw["executor_token_protected"] != "local-secret-token"

    monkeypatch.setenv("EXECUTOR_NAME", "环境变量终端")
    settings = executor_config.load_executor_settings(config_path)
    assert settings.executor_api_url == "http://192.168.1.20:8123/api"
    assert settings.executor_name == "环境变量终端"
    settings.validate_registration()


def test_pairing_code_is_exchanged_for_device_credentials(monkeypatch) -> None:
    from agent.client import pair_executor

    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"id": "node-1", "token": "device-token", "name": "运营电脑-01"}

    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, *, json: dict, timeout: int):
        calls.append((url, json))
        return Response()

    monkeypatch.setattr("agent.client.httpx.post", fake_post)
    result = pair_executor("http://192.168.1.20:8123/api", "ABCD2345", "OPS-PC")
    assert result["id"] == "node-1"
    assert calls == [("http://192.168.1.20:8123/api/executors/pair", {"code": "ABCD2345", "hostname": "OPS-PC"})]


def test_executor_config_rejects_non_http_backend(tmp_path) -> None:
    assert hasattr(executor_config, "save_executor_config")
    assert hasattr(executor_config, "load_executor_settings")
    config_path = tmp_path / "config.json"
    executor_config.save_executor_config(
        config_path,
        {
            "executor_api_url": "file:///tmp/backend",
            "executor_id": "node-id",
            "executor_token": "token",
        },
    )
    with pytest.raises(ValueError, match="HTTP"):
        executor_config.load_executor_settings(config_path)


def test_startup_diagnostics_reports_missing_explicit_chrome(tmp_path) -> None:
    settings = executor_config.ExecutorSettings(
        executor_api_url="http://127.0.0.1:8106/api",
        executor_id="node-id",
        executor_token="token",
        chrome_executable_path=str(tmp_path / "missing-chrome.exe"),
    )

    result = diagnose_startup(settings)

    assert result.ok is False
    assert "Chrome" in result.message


def test_startup_diagnostics_verifies_executor_credentials() -> None:
    calls: list[str] = []

    class HealthyClient:
        def __init__(self, _settings) -> None:
            calls.append("created")

        def heartbeat(self, hostname: str) -> dict:
            calls.append(hostname)
            return {"status": "online"}

        def close(self) -> None:
            calls.append("closed")

    settings = executor_config.ExecutorSettings(
        executor_api_url="http://127.0.0.1:8106/api",
        executor_id="node-id",
        executor_token="token",
    )

    result = diagnose_startup(settings, client_factory=HealthyClient)

    assert result.ok is True
    assert "连接成功" in result.message
    assert calls[-1] == "closed"


def test_poll_delay_stays_inside_configured_operational_range() -> None:
    assert poll_delay(8, 3, random_value=0.0) == 5
    assert poll_delay(8, 3, random_value=1.0) == 11
