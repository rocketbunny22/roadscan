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
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(app.quit)
    timeout.start(2000)
    try:
        assert run_gui(demo_transport(), save_history=False) == 0
    finally:
        timeout.stop()
    assert "1HGCM82633A004352" in str(state.get("output", ""))
    assert app.thread().isRunning()


def test_gui_preserves_multiple_ecu_values_and_replaces_each_poll_sample() -> None:
    app = QApplication.instance() or QApplication([])
    transport = demo_transport()
    transport._responses[b"\x01\x0c"] = [
        bytes.fromhex("410C1AF8"),
        bytes.fromhex("410C1B00"),
    ]
    snapshots: dict[str, str] = {}
    phase = "start"
    window = None
    attempts = 0
    timer = QTimer()

    def advance() -> None:
        nonlocal phase, window, attempts
        attempts += 1
        if window is None:
            window = next(
                (
                    candidate
                    for candidate in app.topLevelWidgets()
                    if candidate.isVisible() and candidate.windowTitle().startswith("RoadScan")
                ),
                None,
            )
            if window is None:
                return
        if attempts >= 250:
            timer.stop()
            window.close()
            return
        output = window.findChild(QTextEdit).toPlainText()
        if phase == "start":
            window.scan_button.click()
            phase = "scan"
        elif phase == "scan" and window.thread is None:
            snapshots["scan"] = output
            # Include a different PID first and duplicate one ECU's reading.
            transport._responses[b"\x01\x0c"] = [
                bytes.fromhex("410DFF"),
                bytes.fromhex("410C1F40"),
                bytes.fromhex("410C2328"),
                bytes.fromhex("410C2328"),
            ]
            window.monitor_button.click()
            phase = "multiple"
        elif phase == "multiple" and "Engine RPM: 2250.0 rpm" in output:
            snapshots["multiple"] = output
            transport._responses[b"\x01\x0c"] = [bytes.fromhex("410C2580")]
            phase = "single"
        elif phase == "single" and "Engine RPM: 2400.0 rpm" in output:
            snapshots["single"] = output
            timer.stop()
            window.close()

    timer.timeout.connect(advance)
    timer.start(20)
    try:
        assert run_gui(transport, save_history=False) == 0
    finally:
        timer.stop()

    assert set(snapshots) == {"scan", "multiple", "single"}
    assert "Engine RPM: 1726.0 rpm" in snapshots["scan"]
    assert "Engine RPM: 1728.0 rpm" in snapshots["scan"]
    assert "Engine RPM: 2000.0 rpm" in snapshots["multiple"]
    assert "Engine RPM: 2250.0 rpm" in snapshots["multiple"]
    assert snapshots["multiple"].count("Engine RPM:") == 2
    assert "1726.0" not in snapshots["multiple"]
    assert "1728.0" not in snapshots["multiple"]
    assert snapshots["single"].count("Engine RPM:") == 1
    assert "Engine RPM: 2400.0 rpm" in snapshots["single"]
    for output in snapshots.values():
        assert "Vehicle speed: 60 km/h" in output
