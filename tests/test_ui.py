import os
from datetime import UTC, datetime

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QTextEdit

from roadscan import ui
from roadscan.demo import demo_transport
from roadscan.models import DiagnosticTroubleCode, LiveValue, ScanResult
from roadscan.storage import ScanHistory
from roadscan.transports.replay import ReplayTransport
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


def test_history_is_readable_and_can_return_to_current_view(tmp_path, monkeypatch) -> None:
    history_path = tmp_path / "scans.db"
    result = ScanResult(
        started_at=datetime(2026, 9, 16, 14, 30, tzinfo=UTC),
        adapter_name="Saved ELM327",
        vin="1HGCM82633A004352",
        live_values=[LiveValue("rpm", "Engine RPM", 850.0, "rpm")],
        trouble_codes=[DiagnosticTroubleCode("P0133", "stored", "Oxygen sensor response is slow")],
        warnings=["Saved warning"],
    )
    ScanHistory(history_path).save(result)
    monkeypatch.setattr(ui, "DEFAULT_HISTORY_PATH", history_path)

    app = QApplication.instance() or QApplication([])
    state: dict[str, object] = {}

    def inspect_history() -> None:
        window = next(
            candidate
            for candidate in app.topLevelWidgets()
            if candidate.isVisible() and candidate.windowTitle().startswith("RoadScan")
        )
        history_button = next(
            button for button in window.findChildren(QPushButton) if button.text() == "Show history"
        )
        history_button.click()
        output = window.findChild(QTextEdit).toPlainText()
        history_picker = next(
            picker
            for picker in window.findChildren(QComboBox)
            if picker.accessibleName() == "Saved scan"
        )
        state["history_output"] = output
        state["history_label"] = history_picker.currentText()
        state["history_visible"] = history_picker.isVisible()
        state["back_label"] = history_button.text()
        history_button.click()
        state["current_output"] = window.findChild(QTextEdit).toPlainText()
        state["current_label"] = history_button.text()
        window.close()

    QTimer.singleShot(0, inspect_history)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(app.quit)
    timeout.start(2000)
    try:
        assert run_gui(demo_transport(), save_history=False) == 0
    finally:
        timeout.stop()

    assert state["history_visible"] is True
    assert state["back_label"] == "Back to current scan"
    assert "Sep 16, 2026" in str(state["history_label"])
    assert "1HGCM82633A004352" in str(state["history_label"])
    assert "Adapter: Saved ELM327" in str(state["history_output"])
    assert "Engine RPM: 850.0 rpm" in str(state["history_output"])
    assert "P0133 (stored): Oxygen sensor response is slow" in str(state["history_output"])
    assert '"adapter_name"' not in str(state["history_output"])
    assert state["current_output"] == "No scan has been run in this session yet."
    assert state["current_label"] == "Show history"


def test_guarded_clear_saves_pre_and_post_scans_and_sends_once(tmp_path, monkeypatch) -> None:
    class ClearingReplayTransport(ReplayTransport):
        def __init__(self) -> None:
            responses = dict(demo_transport()._responses)
            responses[b"\x01\x0c"] = [bytes.fromhex("410C0000")]
            responses[b"\x01\x0d"] = [bytes.fromhex("410D00")]
            responses[b"\x04"] = [b"\x44"]
            super().__init__(responses)
            self.clear_requests = 0

        def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
            responses = super().request(payload, timeout_seconds)
            if payload == b"\x04":
                self.clear_requests += 1
                self._responses[b"\x03"] = [b"\x43\x00\x00"]
            return responses

    history_path = tmp_path / "scans.db"
    monkeypatch.setattr(ui, "DEFAULT_HISTORY_PATH", history_path)
    transport = ClearingReplayTransport()
    app = QApplication.instance() or QApplication([])
    state: dict[str, object] = {}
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
        if phase == "start":
            window.scan_button.click()
            phase = "scan"
        elif phase == "scan" and window.thread is None:
            window.start_clear_codes(
                transport,
                confirmation="CLEAR",
                engine_off_confirmed=True,
            )
            phase = "clear"
        elif phase == "clear" and window.clear_thread is None:
            state["output"] = window.output.toPlainText()
            state["status"] = window.status.text()
            timer.stop()
            window.close()

    timer.timeout.connect(advance)
    timer.start(20)
    try:
        assert run_gui(transport, save_history=True) == 0
    finally:
        timer.stop()

    records = ScanHistory(history_path).list()
    assert transport.clear_requests == 1
    assert len(records) == 3
    assert any("Pre-clear safety snapshot" in warning for warning in records[1]["warnings"])
    assert any("Post-clear verification" in warning for warning in records[0]["warnings"])
    assert records[1]["trouble_codes"][0]["code"] == "P0133"
    assert records[0]["trouble_codes"] == []
    assert "P0133" not in str(state["output"])
    assert str(state["status"]).startswith("Clear request acknowledged")
