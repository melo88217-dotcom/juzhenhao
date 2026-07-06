from threading import Event, Thread
import tkinter as tk
from tkinter import messagebox, ttk
import msvcrt
from pathlib import Path

from .main import ExecutorAgent


class InstanceLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.handle = None
        self.acquired = False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        if self.handle.tell() == 0:
            self.handle.write(b"\0")
            self.handle.flush()
        self.handle.seek(0)
        try:
            msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self.handle.close()
            self.handle = None
            return False
        self.acquired = True
        return True

    def release(self) -> None:
        if not self.handle:
            return
        if self.acquired:
            self.handle.seek(0)
            msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
        self.handle.close()
        self.handle = None
        self.acquired = False


def show_already_running() -> None:
    root = tk.Tk()
    root.withdraw()
    messagebox.showinfo("执行端已运行", "执行端已经在运行，请勿重复启动。", parent=root)
    root.destroy()


class ShutdownController:
    def __init__(self, root, worker, stop_event: Event, status) -> None:
        self.root = root
        self.worker = worker
        self.stop_event = stop_event
        self.status = status

    def request(self) -> None:
        self.status.config(text="正在彻底退出，请稍候…")
        self.stop_event.set()
        self._finish_when_stopped()

    def _finish_when_stopped(self) -> None:
        if self.worker.is_alive():
            self.root.after(100, self._finish_when_stopped)
            return
        self.root.destroy()


def run_control_panel(agent: ExecutorAgent) -> None:
    root = tk.Tk()
    root.title("致雅传媒执行端")
    root.geometry("420x220")
    root.resizable(False, False)

    frame = ttk.Frame(root, padding=28)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="执行端运行中", font=("Microsoft YaHei UI", 16, "bold")).pack(pady=(0, 12))
    status = ttk.Label(frame, text="正在监听任务。关闭窗口会彻底退出执行端。")
    status.pack(pady=(0, 24))

    stop_event = Event()
    worker = Thread(target=agent.run, args=(stop_event,), name="executor-agent")
    controller = ShutdownController(root, worker, stop_event, status)
    ttk.Button(frame, text="彻底退出执行端", command=controller.request).pack()
    root.protocol("WM_DELETE_WINDOW", controller.request)

    worker.start()
    root.mainloop()
    if worker.is_alive():
        stop_event.set()
        worker.join(timeout=15)
