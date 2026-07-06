from threading import Event

from agent.main import ExecutorAgent


def test_executor_stop_signal_closes_browser_and_client() -> None:
    calls: list[str] = []
    stop_event = Event()

    class Client:
        def heartbeat(self, _hostname: str) -> None:
            calls.append("heartbeat")
            stop_event.set()

        def claim(self):
            calls.append("claim")
            return None

        def close(self) -> None:
            calls.append("client.close")

    class Browsers:
        def start(self) -> None:
            calls.append("browsers.start")

        def close(self) -> None:
            calls.append("browsers.close")

    agent = ExecutorAgent.__new__(ExecutorAgent)
    agent.settings = type("Settings", (), {
        "executor_name": "test",
        "executor_poll_seconds": 8,
        "executor_poll_jitter_seconds": 0,
    })()
    agent.client = Client()
    agent.browsers = Browsers()

    agent.run(stop_event)

    assert calls == ["browsers.start", "heartbeat", "claim", "browsers.close", "client.close"]


def test_shutdown_controller_stops_worker_before_destroying_window() -> None:
    from agent.control import ShutdownController

    stop_event = Event()

    class Worker:
        def is_alive(self) -> bool:
            return not stop_event.is_set()

    class Root:
        destroyed = False

        def after(self, _milliseconds: int, callback) -> None:
            callback()

        def destroy(self) -> None:
            self.destroyed = True

    class Status:
        value = ""

        def config(self, *, text: str) -> None:
            self.value = text

    root = Root()
    status = Status()
    controller = ShutdownController(root, Worker(), stop_event, status)

    controller.request()

    assert stop_event.is_set()
    assert status.value == "正在彻底退出，请稍候…"
    assert root.destroyed is True


def test_instance_lock_rejects_a_second_executor(tmp_path) -> None:
    from agent.control import InstanceLock

    first = InstanceLock(tmp_path / "executor.lock")
    second = InstanceLock(tmp_path / "executor.lock")

    try:
        assert first.acquire() is True
        assert second.acquire() is False
    finally:
        second.release()
        first.release()
