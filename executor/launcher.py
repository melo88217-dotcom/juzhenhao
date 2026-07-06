from agent.config import default_config_path, load_executor_settings
from agent.control import InstanceLock, run_control_panel, show_already_running
from agent.diagnostics import diagnose_startup
from agent.main import ExecutorAgent
from agent.setup_gui import run_setup


def main() -> None:
    config_path = default_config_path()
    instance_lock = InstanceLock(config_path.parent / "executor.lock")
    if not instance_lock.acquire():
        show_already_running()
        return
    try:
        _run(config_path)
    finally:
        instance_lock.release()


def _run(config_path) -> None:
    if not config_path.exists() and not run_setup(config_path):
        return
    try:
        settings = load_executor_settings(config_path)
    except Exception:
        if not run_setup(config_path):
            return
        settings = load_executor_settings(config_path)
    diagnosis = diagnose_startup(settings)
    if diagnosis.requires_pairing:
        if not run_setup(config_path):
            return
        settings = load_executor_settings(config_path)
    run_control_panel(ExecutorAgent(settings))


if __name__ == "__main__":
    main()
