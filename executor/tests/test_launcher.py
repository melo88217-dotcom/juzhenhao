from pathlib import Path

import launcher
from agent.diagnostics import DiagnosticResult


def test_invalid_saved_credentials_reopen_pairing_setup(monkeypatch, tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    settings_before = object()
    settings_after = object()
    loaded_settings = iter((settings_before, settings_after))
    setup_calls: list[Path] = []
    agent_runs: list[object] = []

    monkeypatch.setattr(launcher, "default_config_path", lambda: config_path)
    monkeypatch.setattr(launcher, "load_executor_settings", lambda _path: next(loaded_settings))
    monkeypatch.setattr(
        launcher,
        "diagnose_startup",
        lambda settings: DiagnosticResult(False, "终端 ID 或令牌无效", requires_pairing=True),
        raising=False,
    )
    monkeypatch.setattr(launcher, "run_setup", lambda path: setup_calls.append(path) or True)

    class FakeAgent:
        def __init__(self, settings) -> None:
            agent_runs.append(settings)

        def run(self) -> None:
            agent_runs.append("run")

    monkeypatch.setattr(launcher, "ExecutorAgent", FakeAgent)
    monkeypatch.setattr(launcher, "run_control_panel", lambda agent: agent.run())

    launcher.main()

    assert setup_calls == [config_path]
    assert agent_runs == [settings_after, "run"]
