"""Standalone PySide6 desktop shell for 脉迹 Vitalis (safe under pythonw.exe)."""

from __future__ import annotations

import ctypes
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

# 1. Ensure Miniconda DLL paths are present even when launched directly from Explorer
APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = DATA_DIR / "desktop.log"

_conda_root = Path(sys.prefix)
_extra_paths = [
    str(_conda_root),
    str(_conda_root / "Library" / "bin"),
    str(_conda_root / "Scripts"),
]
os.environ["PATH"] = os.pathsep.join(_extra_paths + [os.environ.get("PATH", "")])

# 2. Under pythonw.exe, sys.stdout and sys.stderr are None, which crashes uvicorn logging!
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


from PySide6.QtCore import QObject, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow
import uvicorn

from backend.server import app as fastapi_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_port(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.05)


def _create_app_pixmap(size: int = 128) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#0d9488"))
    grad.setColorAt(1.0, QColor("#0284c7"))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(6, 6, size - 12, size - 12, 28, 28)

    pen = QPen(QColor("#ffffff"))
    pen.setWidthF(8.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    path = QPainterPath()
    pts = [
        (22, 68),
        (40, 68),
        (50, 42),
        (62, 92),
        (75, 32),
        (87, 74),
        (96, 64),
        (106, 64),
    ]
    path.moveTo(QPointF(*pts[0]))
    for x, y in pts[1:]:
        path.lineTo(QPointF(x, y))
    p.drawPath(path)
    p.end()
    return pix


def _create_app_icon() -> QIcon:
    pix = _create_app_pixmap(128)
    ico_path = APP_DIR / "vitalis.ico"
    if not ico_path.exists():
        try:
            pix.save(str(ico_path), "ICO")
        except Exception:
            pass
    return QIcon(pix)


class DesktopBridge(QObject):
    def __init__(self, parent: QMainWindow) -> None:
        super().__init__(parent)
        self._parent = parent

    @Slot(result=str)
    def selectHealthArchive(self) -> str:
        start_dir = str(ROOT_DIR)
        path, _ = QFileDialog.getOpenFileName(
            self._parent,
            "选择苹果健康导出包 (导出.zip 或 导出.xml)",
            start_dir,
            "Apple Health 导出文件 (*.zip *.xml);;所有文件 (*.*)",
        )
        return path or ""


class VitalisMainWindow(QMainWindow):
    def __init__(self, url: str, server: uvicorn.Server) -> None:
        super().__init__()
        self._server = server
        self.setWindowTitle("脉迹 Vitalis — 个人生理健康分析工作台")
        self.setWindowIcon(_create_app_icon())
        self.resize(1380, 880)
        self.setMinimumSize(1020, 660)

        self.web = QWebEngineView(self)
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

        self.channel = QWebChannel(self.web.page())
        self.bridge = DesktopBridge(self)
        self.channel.registerObject("vitalisBridge", self.bridge)
        self.web.page().setWebChannel(self.channel)

        self.web.setUrl(QUrl(url))
        self.setCentralWidget(self.web)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._server.should_exit = True
        super().closeEvent(event)


def main() -> None:
    try:
        os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
        port = _find_free_port()

        # Pass log_config=None so uvicorn never touches sys.stdout.isatty() under pythonw.exe
        config = uvicorn.Config(
            fastapi_app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        srv_thread = threading.Thread(target=server.run, daemon=True)
        srv_thread.start()
        _wait_for_port(port)

        qt_app = QApplication(sys.argv)
        qt_app.setApplicationName("脉迹 Vitalis")
        qt_app.setOrganizationName("Vitalis")
        icon = _create_app_icon()
        qt_app.setWindowIcon(icon)

        win = VitalisMainWindow(f"http://127.0.0.1:{port}/", server)
        win.showNormal()
        win.raise_()
        win.activateWindow()

        exit_code = qt_app.exec()
        server.should_exit = True
        sys.exit(exit_code)
    except Exception:
        _show_fatal_error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
