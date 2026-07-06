import json
import socket
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .client import pair_executor
from .config import ExecutorSettings, default_config_path, load_executor_settings, save_executor_config
from .diagnostics import diagnose_startup


def run_setup(config_path: Path | None = None) -> bool:
    target = config_path or default_config_path()
    existing = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    root = tk.Tk()
    root.title("致雅传媒桌面助手")
    root.geometry("590x390")
    root.resizable(False, False)
    values = {
        "executor_api_url": tk.StringVar(value=existing.get("executor_api_url", "")),
        "pairing_code": tk.StringVar(),
        "executor_name": tk.StringVar(value=existing.get("executor_name", socket.gethostname())),
        "chrome_executable_path": tk.StringVar(value=existing.get("chrome_executable_path", "")),
    }
    saved = False

    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="连接致雅传媒矩阵管理平台", font=("Microsoft YaHei UI", 16, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
    )
    ttk.Label(
        frame,
        text="在管理平台的“执行终端”页面生成 8 位配对码，然后在这台运营电脑完成配对。",
        foreground="#666",
    ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 16))
    fields = [
        ("服务器 API 地址", "executor_api_url"),
        ("8 位配对码", "pairing_code"),
        ("本机显示名称", "executor_name"),
        ("Chrome 路径（可留空）", "chrome_executable_path"),
    ]
    for row, (label, key) in enumerate(fields, start=2):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=8)
        ttk.Entry(frame, textvariable=values[key], width=48).grid(row=row, column=1, sticky="ew", padx=(12, 6), pady=8)
        if key == "chrome_executable_path":
            ttk.Button(
                frame,
                text="选择",
                command=lambda: values["chrome_executable_path"].set(
                    filedialog.askopenfilename(filetypes=[("Chrome", "chrome.exe"), ("程序", "*.exe")])
                ),
            ).grid(row=row, column=2, pady=8)

    def pair_and_save() -> None:
        nonlocal saved
        api_url = values["executor_api_url"].get().strip().rstrip("/")
        code = values["pairing_code"].get().strip()
        if not api_url.lower().startswith(("http://", "https://")) or len(code) != 8:
            messagebox.showerror("信息不完整", "请填写 HTTP(S) API 地址和 8 位配对码。", parent=root)
            return
        try:
            device = pair_executor(api_url, code, socket.gethostname())
            payload = {
                "executor_api_url": api_url,
                "executor_id": device["id"],
                "executor_token": device["token"],
                "executor_name": values["executor_name"].get().strip() or device["name"],
                "chrome_executable_path": values["chrome_executable_path"].get().strip(),
                "executor_browser_mode": "automated",
            }
            save_executor_config(target, payload)
            load_executor_settings(target)
        except Exception as exc:
            messagebox.showerror("配对失败", str(exc), parent=root)
            return
        saved = True
        messagebox.showinfo("配对成功", "设备凭证已加密保存在当前 Windows 用户目录。", parent=root)
        root.destroy()

    def test_existing_connection() -> None:
        try:
            settings = load_executor_settings(target)
            result = diagnose_startup(settings)
        except Exception as exc:
            messagebox.showerror("连接检查", str(exc), parent=root)
            return
        messagebox.showinfo("连接检查", result.message, parent=root) if result.ok else messagebox.showerror(
            "连接检查", result.message, parent=root
        )

    actions = ttk.Frame(frame)
    actions.grid(row=7, column=1, sticky="e", pady=(22, 0))
    ttk.Button(actions, text="检查已有连接", command=test_existing_connection).pack(side="left", padx=(0, 8))
    ttk.Button(actions, text="配对并启动", command=pair_and_save).pack(side="left")
    frame.columnconfigure(1, weight=1)
    root.mainloop()
    return saved
