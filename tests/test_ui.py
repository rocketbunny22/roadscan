import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTextEdit

from roadscan.demo import demo_transport
from roadscan.ui import run_gui


def test_demo_gui_completes_background_scan() -> None:
    app = QApplication.instance() or QApplication([])
    state: dict[str, object] = {"attempts": 0, "phase": "scan"}

    def start_scan() -> None:
        windows = [
            window
            for window in QApplication.topLevelWidgets()
            if window.windowTitle().startswith("RoadScan")
        ]
        if not windows:
            QTimer.singleShot(10, start_scan)
            return
        window = windows[0]
        state["window"] = window
        scan = next(
            button
            for button in window.findChildren(QPushButton)
            if button.text() == "Run diagnostic scan"
        )
        scan.click()
        QTimer.singleShot(10, check_result)

    def check_result() -> None:
        window = state["window"]
        output = window.findChild(QTextEdit).toPlainText()
        buttons = window.findChildren(QPushButton)
        scan = next(
            button for button in buttons if button.text() in {"Run diagnostic scan", "Cancel scan"}
        )
        if (
            state["phase"] == "scan"
            and "1HGCM82633A004352" in output
            and scan.text() == "Run diagnostic scan"
        ):
            monitor = next(button for button in buttons if button.text() == "Start live monitoring")
            monitor.click()
            scan.click()
            state["phase"] = "rescan"
            QTimer.singleShot(10, check_result)
            return
        scan_complete = any(
            label.text().startswith("Scan complete") for label in window.findChildren(QLabel)
        )
        if state["phase"] == "rescan" and scan_complete and scan.text() == "Run diagnostic scan":
            state["output"] = output
            window.close()
            return
        state["attempts"] = int(state["attempts"]) + 1
        if state["attempts"] >= 100:
            state["output"] = output
            window.close()
            return
        QTimer.singleShot(10, check_result)

    QTimer.singleShot(0, start_scan)
    QTimer.singleShot(2000, app.quit)
    assert run_gui(demo_transport(), save_history=False) == 0
    assert "1HGCM82633A004352" in str(state.get("output", ""))
    assert app.thread().isRunning()
