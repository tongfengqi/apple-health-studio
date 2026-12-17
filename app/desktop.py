"""Ultra-fast standalone desktop launcher for 脉迹 Vitalis (Chrome/Edge --app mode + optional Qt fallback)."""

from __future__ import annotations

import argparse
import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

# 1. Ensure Miniconda DLL paths are present even when launched directly from Explorer
APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = DATA_DIR / "desktop.log"
PROFILE_DIR = DATA_DIR / "browser_profile"

_conda_root = Path(sys.prefix)
_extra_paths = [
    str(_conda_root),
    str(_conda_root / "Library" / "bin"),
    str(_conda_root / "Scripts"),
]
os.environ["PATH"] = os.pathsep.join(_extra_paths + [os.environ.get("PATH", "")])

# 2. Under pythonw.exe, sys.stdout and sys.stderr are None, which crashes uvicorn logging
if sys.stdout is None or sys.stderr is None:
    _log_stream = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log_stream
    if sys.stderr is None:
        sys.stderr = _log_stream

if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def _show_fatal_error(msg: str) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] FATAL:\n{msg}\n")
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            f"程序启动遇到异常，详情已写入 data\\desktop.log：\n\n{msg[:900]}",
            "脉迹 Vitalis 启动错误",
            0x10,
        )
    except Exception:
        pass


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_port(port: int, timeout: float = 12.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.025)
    return False


def _find_chromium_browser() -> Optional[str]:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe" if local_app else Path(""),
        Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for c in candidates:
        if c and c.is_file():
            return str(c)
    return None


def _start_server():
    import uvicorn
    from backend.server import app as fastapi_app

    port = _find_free_port()
    config = uvicorn.Config(
        fastapi_app,
        host="127.0.0.1",
        port=port,
        log_config=None,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    if not _wait_for_port(port):
        raise RuntimeError("本地健康数据服务启动超时")
    return server, f"http://127.0.0.1:{port}/"


def _run_browser_app_mode() -> int:
    browser = _find_chromium_browser()
    if not browser:
        return _run_qt_fallback()

    server, url = _start_server()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        browser,
        f"--app={url}",
        f"--user-data-dir={PROFILE_DIR}",
        "--window-size=1380,880",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]
    proc = subprocess.Popen(cmd, cwd=str(ROOT_DIR))
    try:
        proc.wait()
    finally:
        server.should_exit = True
    return 0


def _run_qt_fallback() -> int:
    from PySide6.QtCore import QObject, QUrl, Slot
    from PySide6.QtGui import QIcon
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow

    server, url = _start_server()
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("脉迹 Vitalis")
    ico_path = APP_DIR / "vitalis.ico"
    if ico_path.is_file():
        qt_app.setWindowIcon(QIcon(str(ico_path)))

    class Bridge(QObject):
        def __init__(self, parent: QMainWindow) -> None:
            super().__init__(parent)
            self._parent = parent

        @Slot(result=str)
        def selectHealthArchive(self) -> str:
            path, _ = QFileDialog.getOpenFileName(
                self._parent,
                "选择苹果健康导出包 (导出.zip 或 导出.xml)",
                str(ROOT_DIR),
                "Apple Health 导出文件 (*.zip *.xml);;所有文件 (*.*)",
            )
            return path or ""

    win = QMainWindow()
    win.setWindowTitle("脉迹 Vitalis — 个人生理健康分析工作台")
    win.resize(1380, 880)
    web = QWebEngineView(win)
    web.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    ch = QWebChannel(web.page())
    ch.registerObject("vitalisBridge", Bridge(win))
    web.page().setWebChannel(ch)
    web.setUrl(QUrl(url))
    win.setCentralWidget(web)
    win.showNormal()
    code = qt_app.exec()
    server.should_exit = True
    return code


def main() -> None:
    parser = argparse.ArgumentParser(description="脉迹 Vitalis Desktop Launcher")
    parser.add_argument("--mode", choices=["app", "qt"], default="app", help="app=Chrome/Edge --app (fast), qt=PySide6")
    args, _ = parser.parse_known_args()
    try:
        code = _run_qt_fallback() if args.mode == "qt" else _run_browser_app_mode()
        sys.exit(code)
    except Exception:
        _show_fatal_error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
