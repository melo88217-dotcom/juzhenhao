from pathlib import Path
import os
import subprocess
from typing import Any, Callable

from playwright.sync_api import BrowserContext, Playwright, sync_playwright

from .config import ExecutorSettings


class BrowserManager:
    def __init__(
        self,
        settings: ExecutorSettings,
        *,
        popen_factory: Callable[[list[str]], Any] = subprocess.Popen,
    ):
        self.settings = settings
        self.popen_factory = popen_factory
        self.playwright: Playwright | None = None
        self.contexts: dict[str, BrowserContext] = {}

    def start(self) -> None:
        self.settings.profile_root.mkdir(parents=True, exist_ok=True)
        if self.settings.executor_browser_mode == "automated":
            self.playwright = sync_playwright().start()

    def _chrome_executable(self) -> Path:
        if self.settings.chrome_executable_path:
            path = Path(self.settings.chrome_executable_path)
            if path.is_file():
                return path
            raise RuntimeError(f"Chrome 程序不存在：{path}")
        candidates = (
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe",
        )
        for path in candidates:
            if path.is_file():
                return path
        raise RuntimeError("未找到 Google Chrome，请设置 CHROME_EXECUTABLE_PATH")

    def open_manual(self, account_id: str, url: str) -> dict[str, str]:
        profile_dir = (self.settings.profile_root / account_id).resolve()
        profile_dir.mkdir(parents=True, exist_ok=True)
        chrome = self._chrome_executable()
        command = [str(chrome), f"--user-data-dir={profile_dir}", "--start-maximized", url]
        self.popen_factory(command)
        return {"browser_mode": "manual", "page_url": url, "profile_dir": str(profile_dir)}

    def context_for(self, account_id: str) -> BrowserContext:
        if self.settings.executor_browser_mode != "automated":
            raise RuntimeError("人工浏览器模式不提供 Playwright 浏览器上下文")
        if account_id in self.contexts:
            context = self.contexts[account_id]
            try:
                if context.pages:
                    return context
            except Exception:
                pass
            self.contexts.pop(account_id, None)
        if not self.playwright:
            raise RuntimeError("浏览器管理器尚未启动")
        profile_dir = (self.settings.profile_root / account_id).resolve()
        profile_dir.mkdir(parents=True, exist_ok=True)
        chrome = self._chrome_executable()
        context = self.playwright.chromium.launch_persistent_context(
            str(profile_dir),
            executable_path=str(chrome),
            headless=False,
            args=["--start-maximized"],
            no_viewport=True,
        )
        self.contexts[account_id] = context
        return context

    def close(self) -> None:
        for context in self.contexts.values():
            try:
                context.close()
            except Exception:
                pass
        self.contexts.clear()
        if self.playwright:
            self.playwright.stop()
            self.playwright = None
