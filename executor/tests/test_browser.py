from pathlib import Path

from agent.browser import BrowserManager
from agent.config import ExecutorSettings


def test_manual_browser_uses_normal_chrome_without_playwright_flags(tmp_path) -> None:
    chrome = tmp_path / "chrome.exe"
    chrome.write_bytes(b"")
    commands: list[list[str]] = []

    def fake_popen(command: list[str]) -> object:
        commands.append(command)
        return object()

    settings = ExecutorSettings(
        executor_api_url="http://127.0.0.1:8106/api",
        executor_id="node-id",
        executor_token="token",
        executor_browser_mode="manual",
        chrome_executable_path=str(chrome),
        profile_root=tmp_path / "profiles",
    )
    manager = BrowserManager(settings, popen_factory=fake_popen)

    result = manager.open_manual("account-1", "https://creator.douyin.com/")

    assert result["browser_mode"] == "manual"
    assert commands == [[
        str(chrome),
        f"--user-data-dir={Path(tmp_path / 'profiles' / 'account-1').resolve()}",
        "--start-maximized",
        "https://creator.douyin.com/",
    ]]
    assert "--no-sandbox" not in commands[0]
    assert "--enable-automation" not in commands[0]


def test_automated_browser_uses_local_persistent_context_for_large_file_uploads(tmp_path) -> None:
    chrome = tmp_path / "chrome.exe"
    chrome.write_bytes(b"")
    launches: list[tuple[str, dict[str, object]]] = []

    class Context:
        pages = [object()]

    class Chromium:
        def launch_persistent_context(self, user_data_dir: str, **options: object):
            launches.append((user_data_dir, options))
            return Context()

    class Playwright:
        chromium = Chromium()

    settings = ExecutorSettings(
        executor_api_url="http://127.0.0.1:8106/api",
        executor_id="node-id",
        executor_token="token",
        executor_browser_mode="automated",
        chrome_executable_path=str(chrome),
        profile_root=tmp_path / "profiles",
    )
    manager = BrowserManager(settings)
    manager.playwright = Playwright()  # type: ignore[assignment]

    context = manager.context_for("account-1")

    assert context.pages
    assert launches == [(
        str(Path(tmp_path / "profiles" / "account-1").resolve()),
        {
            "executable_path": str(chrome),
            "headless": False,
            "args": ["--start-maximized"],
            "no_viewport": True,
        },
    )]
