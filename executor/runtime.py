import argparse
import json

from playwright.sync_api import sync_playwright

from agent.config import load_executor_settings
from agent.main import ExecutorAgent


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--browser-self-test", action="store_true")
    parser.add_argument("--chrome-executable")
    parser.add_argument("--profile-dir")
    args, _ = parser.parse_known_args()
    if args.browser_self_test:
        browser_self_test(args.chrome_executable, args.profile_dir)
        return
    ExecutorAgent(load_executor_settings()).run()


def browser_self_test(chrome_executable: str | None, profile_dir: str | None) -> None:
    if not chrome_executable or not profile_dir:
        raise RuntimeError("browser self-test requires executable and profile paths")
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile_dir,
            executable_path=chrome_executable,
            headless=True,
        )
        try:
            page = context.new_page()
            page.set_content("<title>zhiyamedia-browser-ok</title><p>ok</p>")
            print(json.dumps({
                "ok": page.title() == "zhiyamedia-browser-ok",
                "version": context.browser.version if context.browser else "",
            }))
        finally:
            context.close()


if __name__ == "__main__":
    main()
