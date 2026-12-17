"""Standalone PySide6 desktop shell for 脉迹 Vitalis (instant-window parallel boot)."""

from __future__ import annotations

import ctypes
import os
import socket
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


# Import ONLY lightweight QtWidgets first so the native window appears in ~250ms!
from PySide6.QtCore import QObject, QPointF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_port(port: int, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.03)
    return False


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
    ico_path = APP_DIR / "vitalis.ico"
    if ico_path.exists():
        return QIcon(str(ico_path))
    pix = _create_app_pixmap(128)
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


class _BootSignals(QObject):
    server_ready = Signal(str)
    server_failed = Signal(str)


class VitalisMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._server = None
        self._url: Optional[str] = None
        self.web = None
        self.channel = None
        self.bridge = DesktopBridge(self)
        self._signals = _BootSignals()
        self._signals.server_ready.connect(self._on_server_ready)
        self._signals.server_failed.connect(self._on_server_failed)

        self.setWindowTitle("脉迹 Vitalis — 个人生理健康分析工作台")
        self.setWindowIcon(_create_app_icon())
        self.resize(1380, 880)
        self.setMinimumSize(1020, 660)

        self._stack = QStackedWidget(self)
        self._splash = self._build_splash()
        self._stack.addWidget(self._splash)
        self.setCentralWidget(self._stack)

        # Start backend boot thread immediately; init WebEngine after first splash paint!
        threading.Thread(target=self._boot_backend_thread, daemon=True).start()
        QTimer.singleShot(80, self._init_webengine)

    def _build_splash(self) -> QWidget:
        w = QWidget(self)
        w.setStyleSheet("background-color: #f5f7fa;")
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(14)

        icon_lbl = QLabel(w)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(_create_app_pixmap(64))

        title_lbl = QLabel("脉迹 Vitalis", w)
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont("Microsoft YaHei UI", 18, QFont.Weight.Bold)
        title_lbl.setFont(tf)
        title_lbl.setStyleSheet("color: #0f172a;")

        self._status_lbl = QLabel("正在启动本地健康数据引擎...", w)
        self._status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sf = QFont("Microsoft YaHei UI", 10)
        self._status_lbl.setFont(sf)
        self._status_lbl.setStyleSheet("color: #64748b;")

        lay.addWidget(icon_lbl)
        lay.addWidget(title_lbl)
        lay.addWidget(self._status_lbl)
        return w

    def _boot_backend_thread(self) -> None:
        try:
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
            self._server = server
            threading.Thread(target=server.run, daemon=True).start()
            if not _wait_for_port(port):
                raise RuntimeError("本地数据服务端口启动超时")
            self._signals.server_ready.emit(f"http://127.0.0.1:{port}/")
        except Exception:
            self._signals.server_failed.emit(traceback.format_exc())

    def _init_webengine(self) -> None:
        try:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            web = QWebEngineView(self)
            settings = web.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

            channel = QWebChannel(web.page())
            channel.registerObject("vitalisBridge", self.bridge)
            web.page().setWebChannel(channel)
            web.loadFinished.connect(self._on_page_loaded)

            self.web = web
            self.channel = channel
            self._stack.addWidget(web)

            if self._url:
                self.web.setUrl(QUrl(self._url))
        except Exception:
            self._on_server_failed(traceback.format_exc())

    def _on_server_ready(self, url: str) -> None:
        self._url = url
        if self.web is not None:
            self.web.setUrl(QUrl(url))

    def _on_page_loaded(self, ok: bool) -> None:
        if ok and self.web is not None:
            self._stack.setCurrentWidget(self.web)

    def _on_server_failed(self, tb: str) -> None:
        self._status_lbl.setText("启动失败，请查看 data\\desktop.log")
        _show_fatal_error(tb)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self._server is not None:
            self._server.should_exit = True
        super().closeEvent(event)


def main() -> None:
    try:
        os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
        qt_app = QApplication(sys.argv)
        qt_app.setApplicationName("脉迹 Vitalis")
        qt_app.setOrganizationName("Vitalis")
        qt_app.setWindowIcon(_create_app_icon())

        win = VitalisMainWindow()
        win.showNormal()
        win.raise_()
        win.activateWindow()
        qt_app.processEvents()

        exit_code = qt_app.exec()
        if win._server is not None:
            win._server.should_exit = True
        sys.exit(exit_code)
    except Exception:
        _show_fatal_error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
