"""Ultra-fast standalone desktop launcher for 脉迹 Vitalis (Single-Instance Chrome/Edge --app mode)."""

from __future__ import annotations

import argparse
import ctypes
import json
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
STATE_FILE = DATA_DIR / "running.json"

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


def _is_port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _wait_for_port(port: int, timeout: float = 12.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_port_open(port, timeout=0.2):
            return True
        time.sleep(0.025)
    return False


def _find_vitalis_hwnd(browser_pid: Optional[int] = None, title_substr: str = "脉迹 Vitalis") -> int:
    """Find an existing visible Vitalis Chrome/Edge/Qt window handle (HWND), avoiding false matches."""
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        matched_by_pid = ctypes.c_size_t(0)
        matched_by_title = ctypes.c_size_t(0)

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls_buf, 128)
            cls_name = cls_buf.value
            is_app_class = cls_name == "Chrome_WidgetWin_1" or cls_name.startswith("Qt6")
            if not is_app_class:
                return True

            if browser_pid:
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) == browser_pid:
                    matched_by_pid.value = int(hwnd)
                    return False

            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if title_substr in buf.value:
                    matched_by_title.value = int(hwnd)
                    if not browser_pid:
                        return False
            return True

        user32.EnumWindows(enum_cb, 0)
        return int(matched_by_pid.value or matched_by_title.value)
    except Exception:
        return 0


def _focus_hwnd(hwnd: int) -> bool:
    if not hwnd:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        SW_RESTORE = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _focus_existing_window(browser_pid: Optional[int] = None, title_substr: str = "脉迹 Vitalis") -> bool:
    """Bring an already-open Vitalis desktop window to the foreground on Windows."""
    return _focus_hwnd(_find_vitalis_hwnd(browser_pid=browser_pid, title_substr=title_substr))


def _is_window_alive(hwnd: int) -> bool:
    if not hwnd:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        return bool(user32.IsWindow(hwnd))
    except Exception:
        return False


def _get_running_state() -> Optional[dict]:
    if not STATE_FILE.is_file():
        return None
    try:
        info = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        port = int(info.get("port", 0))
        if port > 0 and _is_port_open(port):
            return info
    except Exception:
        pass
    try:
        STATE_FILE.unlink(missing_ok=True)
    except Exception:
        pass
    return None


def _acquire_single_instance_mutex():
    """Return (handle, already_exists) using a Windows named mutex to prevent rapid double-click races."""
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        ERROR_ALREADY_EXISTS = 183
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, "Local\\VitalisHealthDesktopInstance")
        already_exists = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        return handle, already_exists
    except Exception:
        return None, False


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
    return server, port, f"http://127.0.0.1:{port}/"


def _activate_existing_instance(browser: Optional[str]) -> bool:
    """Focus the running Vitalis window, or reopen it against the live backend port if closed."""
    state = _get_running_state()
    browser_pid = int(state.get("browser_pid", 0)) if state else None
    if _focus_existing_window(browser_pid=browser_pid):
        return True
    if state and browser:
        existing_port = int(state["port"])
        subprocess.Popen(
            [
                browser,
                f"--app=http://127.0.0.1:{existing_port}/",
                f"--user-data-dir={PROFILE_DIR}",
                "--start-maximized",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ],
            cwd=str(ROOT_DIR),
        )
        return True
    return False


def _run_browser_app_mode() -> int:
    browser = _find_chromium_browser()
    if not browser:
        return _run_qt_fallback()

    _mutex, already_exists = _acquire_single_instance_mutex()
    if already_exists:
        # Another Vitalis launcher is already running (or starting up right now)
        deadline = time.time() + 4.0
        while time.time() < deadline:
            if _activate_existing_instance(browser):
                return 0
            time.sleep(0.15)
        _focus_existing_window()
        return 0

    if _activate_existing_instance(browser):
        return 0

    server, port, url = _start_server()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        browser,
        f"--app={url}",
        f"--user-data-dir={PROFILE_DIR}",
        "--start-maximized",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]
    launched_at = time.time()
    proc = subprocess.Popen(cmd, cwd=str(ROOT_DIR))
    STATE_FILE.write_text(
        json.dumps({"port": port, "pid": os.getpid(), "browser_pid": proc.pid}, separators=(",", ":")),
        encoding="utf-8",
    )
    try:
        proc.wait()
        # Guard against Chrome IPC handoff if an orphan Chrome process still owned PROFILE_DIR
        if time.time() - launched_at < 3.0:
            hwnd = 0
            detect_deadline = time.time() + 5.0
            while time.time() < detect_deadline and not hwnd:
                hwnd = _find_vitalis_hwnd()
                if not hwnd:
                    time.sleep(0.2)
            while hwnd and _is_window_alive(hwnd):
                time.sleep(0.5)
    finally:
        server.should_exit = True
        try:
            STATE_FILE.unlink(missing_ok=True)
        except Exception:
            pass
    return 0


def _run_qt_fallback() -> int:
    _mutex, already_exists = _acquire_single_instance_mutex()
    if already_exists or _focus_existing_window():
        _focus_existing_window()
        return 0
    from PySide6.QtCore import QObject, QUrl, Slot
    from PySide6.QtGui import QIcon
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow

    server, port, url = _start_server()
    STATE_FILE.write_text(
        json.dumps({"port": port, "pid": os.getpid(), "browser_pid": os.getpid()}, separators=(",", ":")),
        encoding="utf-8",
    )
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
    win.showMaximized()
    try:
        return qt_app.exec()
    finally:
        server.should_exit = True
        try:
            STATE_FILE.unlink(missing_ok=True)
        except Exception:
            pass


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
