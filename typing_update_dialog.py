"""Windows update dialog for public GitHub Releases."""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk
import webbrowser

from typing_updates import RELEASE_PAGE, VERSION, UpdateError, check_update, download_update


def show_update(receiver):
    dialog = tk.Toplevel(receiver.root)
    dialog.title("应用更新")
    dialog.transient(receiver.root)
    dialog.resizable(False, False)
    panel = receiver.card(dialog)
    panel.pack(fill="both", expand=True)
    receiver.label(panel, f"当前版本 {VERSION}", size=13, weight="bold").pack(fill="x")
    status = receiver.label(panel, "检查 GitHub 上的最新版本。", wraplength=355, justify="left", height=3)
    status.pack(fill="x")
    buttons = tk.Frame(panel, bg=panel.cget("bg"))
    buttons.pack(fill="x")
    selected = None

    def run_task(work, finished, pending):
        result = queue.SimpleQueue()
        status.configure(text=pending)
        check.state(["disabled"])
        install.state(["disabled"])

        def worker():
            try:
                result.put((work(), ""))
            except UpdateError as error:
                result.put((None, str(error)))
            except OSError:
                result.put((None, "无法保存安装包，请检查文件权限或磁盘空间。"))

        def poll():
            if not dialog.winfo_exists():
                return
            try:
                value, error = result.get_nowait()
            except queue.Empty:
                receiver.root.after(100, poll)
                return
            check.state(["!disabled"])
            if selected:
                install.state(["!disabled"])
            if error:
                status.configure(text=error)
            else:
                finished(value)

        threading.Thread(target=worker, daemon=True).start()
        receiver.root.after(100, poll)

    def checked(update):
        nonlocal selected
        selected = update
        if update:
            status.configure(text=f"发现 v{update.version}，可下载安装并覆盖当前版本。")
            install.state(["!disabled"])
        else:
            status.configure(text="当前已经是最新版本。")

    def check_release():
        nonlocal selected
        selected = None
        run_task(check_update, checked, "正在检查更新…")

    def launch_installer(path):
        try:
            os.startfile(str(path), "runas")
        except OSError:
            status.configure(text="安装程序未启动。可重试并在 Windows 提示中确认。")
            return
        receiver.close()

    def install_release():
        update = selected
        folder = receiver.https_settings.path.parent / "updates"
        run_task(lambda: download_update(update, folder), launch_installer, "正在下载和校验安装包…")

    check = ttk.Button(buttons, text="检查更新", command=check_release)
    check.pack(side="left")
    install = ttk.Button(buttons, text="下载并安装", style="Primary.TButton", command=install_release)
    install.pack(side="left", padx=(5, 0))
    install.state(["disabled"])
    ttk.Button(buttons, text="打开发布页", command=lambda: webbrowser.open(RELEASE_PAGE)).pack(side="right")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    dialog.grab_set()
    check.focus_set()
