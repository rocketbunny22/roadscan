from __future__ import annotations

import json
import sqlite3
from threading import Event

from roadscan.adapters import AdapterCandidate, discover_serial_adapters
from roadscan.errors import RoadScanError
from roadscan.models import LiveValue, ScanResult
from roadscan.protocol import PID_LABELS, decode_live_value, require_response
from roadscan.service import DiagnosticService
from roadscan.storage import DEFAULT_HISTORY_PATH, ScanHistory
from roadscan.transports.base import ObdTransport
from roadscan.transports.elm327 import Elm327Transport


def run_gui(transport: ObdTransport | None) -> int:
    try:
        from PySide6.QtCore import QObject, QThread, Signal, Slot
        from PySide6.QtWidgets import (
            QApplication,
            QComboBox,
            QHBoxLayout,
            QLabel,
            QMainWindow,
            QPushButton,
            QTextEdit,
            QVBoxLayout,
            QWidget,
        )
    except ImportError as error:
        raise RuntimeError("Install PySide6 to launch the desktop dashboard") from error

    class ScanWorker(QObject):
        progress = Signal(str)
        completed = Signal(object)
        failed = Signal(str)

        def __init__(self, active_transport: ObdTransport) -> None:
            super().__init__()
            self.transport = active_transport
            self.cancelled = Event()

        def cancel(self) -> None:
            self.cancelled.set()

        @Slot()
        def run(self) -> None:
            try:
                with self.transport:
                    result = DiagnosticService(self.transport).scan(
                        on_progress=self.progress.emit, cancelled=self.cancelled.is_set
                    )
                try:
                    ScanHistory(DEFAULT_HISTORY_PATH).save(result)
                except (OSError, sqlite3.Error) as error:
                    result.warnings.append(f"Could not save local scan history: {error}")
                self.completed.emit(result)
            except RoadScanError as error:
                self.failed.emit(str(error))

    class PollWorker(QObject):
        value_received = Signal(object)
        failed = Signal(str)
        stopped = Signal()

        def __init__(self, active_transport: ObdTransport, supported_pids: set[int]) -> None:
            super().__init__()
            self.transport = active_transport
            self.supported_pids = supported_pids
            self.stop_requested = Event()

        def stop(self) -> None:
            self.stop_requested.set()

        @Slot()
        def run(self) -> None:
            try:
                pids = [
                    pid
                    for pid in PID_LABELS
                    if not self.supported_pids or pid in self.supported_pids
                ]
                if not pids:
                    raise RoadScanError("The vehicle does not advertise a supported live-data PID")
                with self.transport:
                    service = DiagnosticService(self.transport)
                    while not self.stop_requested.is_set():
                        for pid in pids:
                            if self.stop_requested.is_set():
                                break
                            try:
                                response = require_response(
                                    service.request(bytes((0x01, pid))), 0x01
                                )
                                self.value_received.emit(decode_live_value(pid, response))
                            except RoadScanError:
                                continue
                        self.stop_requested.wait(0.5)
            except RoadScanError as error:
                self.failed.emit(str(error))
            finally:
                self.stopped.emit()

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("RoadScan — Read-only OBD-II diagnostics")
            self.resize(760, 560)
            self.transport = transport
            self.active_transport: ObdTransport | None = None
            self.last_result: ScanResult | None = None
            self.live_values: dict[str, LiveValue] = {}
            self.candidates: list[AdapterCandidate] = []
            self.worker: ScanWorker | None = None
            self.thread: QThread | None = None
            self.poller: PollWorker | None = None
            self.poll_thread: QThread | None = None

            root = QWidget()
            layout = QVBoxLayout(root)
            layout.addWidget(QLabel("RoadScan only performs read-only generic OBD-II diagnostics."))
            self.status = QLabel()
            self.picker = QComboBox()
            refresh = QPushButton("Refresh adapters")
            refresh.clicked.connect(self.refresh_adapters)
            row = QHBoxLayout()
            row.addWidget(self.picker)
            row.addWidget(refresh)
            layout.addWidget(self.status)
            layout.addLayout(row)
            actions = QHBoxLayout()
            self.scan_button = QPushButton("Run diagnostic scan")
            self.scan_button.clicked.connect(self.scan)
            self.monitor_button = QPushButton("Start live monitoring")
            self.monitor_button.setEnabled(False)
            self.monitor_button.clicked.connect(self.toggle_monitoring)
            history = QPushButton("Show history")
            history.clicked.connect(self.show_history)
            actions.addWidget(self.scan_button)
            actions.addWidget(self.monitor_button)
            actions.addWidget(history)
            layout.addLayout(actions)
            self.output = QTextEdit(readOnly=True)
            layout.addWidget(self.output)
            self.setCentralWidget(root)
            self.refresh_adapters()

        def refresh_adapters(self) -> None:
            self.picker.clear()
            if self.transport is not None:
                self.picker.addItem(self.transport.name)
                self.picker.setEnabled(False)
                self.status.setText("Using the adapter selected at launch.")
                self.scan_button.setEnabled(True)
                return
            self.candidates = discover_serial_adapters()
            for candidate in self.candidates:
                self.picker.addItem(candidate.label, candidate.device)
            self.picker.setEnabled(bool(self.candidates))
            self.scan_button.setEnabled(bool(self.candidates))
            self.status.setText(
                "No USB serial adapters found. Connect one, then select Refresh adapters."
                if not self.candidates
                else f"{len(self.candidates)} USB serial adapter(s) found."
            )

        def selected_transport(self) -> ObdTransport | None:
            if self.transport is not None:
                return self.transport
            device = self.picker.currentData()
            return Elm327Transport(device) if device else None

        def scan(self) -> None:
            if self.worker is not None:
                self.worker.cancel()
                self.status.setText("Cancelling after the current request…")
                self.scan_button.setEnabled(False)
                return
            active = self.selected_transport()
            if active is None:
                self.output.setPlainText("No USB adapter selected.")
                return
            self.stop_monitoring()
            self.active_transport = active
            self.live_values.clear()
            self.worker = ScanWorker(active)
            self.thread = QThread(self)
            self.worker.moveToThread(self.thread)
            self.thread.started.connect(self.worker.run)
            self.worker.progress.connect(self.status.setText)
            self.worker.completed.connect(self.scan_completed)
            self.worker.failed.connect(self.scan_failed)
            self.worker.completed.connect(self.thread.quit)
            self.worker.failed.connect(self.thread.quit)
            self.thread.finished.connect(self.worker.deleteLater)
            self.thread.finished.connect(self.scan_finished)
            self.scan_button.setText("Cancel scan")
            self.monitor_button.setEnabled(False)
            self.status.setText("Starting read-only scan…")
            self.thread.start()

        @Slot(object)
        def scan_completed(self, result: ScanResult) -> None:
            self.last_result = result
            self.live_values = {value.key: value for value in result.live_values}
            self.render_result()
            self.status.setText("Scan complete. Saved to local history when available.")
            self.monitor_button.setEnabled(bool(result.live_values))

        @Slot(str)
        def scan_failed(self, message: str) -> None:
            self.output.setPlainText(f"Scan failed: {message}")
            self.status.setText(message)

        @Slot()
        def scan_finished(self) -> None:
            self.worker = None
            self.thread = None
            self.scan_button.setText("Run diagnostic scan")
            self.scan_button.setEnabled(True)

        def toggle_monitoring(self) -> None:
            if self.poller is not None:
                self.stop_monitoring()
                return
            if self.last_result is None or self.active_transport is None:
                return
            self.poller = PollWorker(self.active_transport, self.last_result.supported_pids)
            self.poll_thread = QThread(self)
            self.poller.moveToThread(self.poll_thread)
            self.poll_thread.started.connect(self.poller.run)
            self.poller.value_received.connect(self.live_value_received)
            self.poller.failed.connect(
                lambda message: self.status.setText(f"Live monitoring stopped: {message}")
            )
            self.poller.stopped.connect(self.poll_thread.quit)
            self.poll_thread.finished.connect(self.poller.deleteLater)
            self.poll_thread.finished.connect(self.poll_finished)
            self.monitor_button.setText("Stop live monitoring")
            self.status.setText("Live monitoring is running in the background.")
            self.poll_thread.start()

        def stop_monitoring(self) -> None:
            if self.poller is not None:
                self.poller.stop()
                self.monitor_button.setEnabled(False)

        @Slot(object)
        def live_value_received(self, value: LiveValue) -> None:
            self.live_values[value.key] = value
            self.render_result(monitoring=True)

        @Slot()
        def poll_finished(self) -> None:
            self.poller = None
            self.poll_thread = None
            self.monitor_button.setText("Start live monitoring")
            self.monitor_button.setEnabled(self.last_result is not None and bool(self.live_values))

        def render_result(self, monitoring: bool = False) -> None:
            if self.last_result is None:
                return
            result = self.last_result
            lines = [f"Adapter: {result.adapter_name}", f"VIN: {result.vin or 'Unavailable'}"]
            if result.readiness is not None:
                readiness = result.readiness
                lines.extend(
                    [
                        "",
                        f"Readiness: MIL {'ON' if readiness.mil_on else 'off'}; {readiness.stored_dtc_count} stored DTC(s); {readiness.ignition_type}",
                        "Incomplete monitors: "
                        + (", ".join(readiness.incomplete_monitors) or "None"),
                    ]
                )
            lines.extend(["", "Live data (monitoring):" if monitoring else "Live data:"])
            lines.extend(
                f"• {value.label}: {value.value} {value.unit or ''}"
                for value in self.live_values.values()
            )
            lines.append("\nTrouble codes:")
            lines.extend(
                f"• {dtc.code} ({dtc.status}): {dtc.description}" for dtc in result.trouble_codes
            ) or lines.append("• None")
            if result.warnings:
                lines.extend(["\nWarnings:", *[f"• {warning}" for warning in result.warnings]])
            self.output.setPlainText("\n".join(lines))

        def show_history(self) -> None:
            try:
                records = ScanHistory(DEFAULT_HISTORY_PATH).list()
            except (OSError, sqlite3.Error, ValueError) as error:
                self.output.setPlainText(f"Could not load scan history: {error}")
                return
            self.output.setPlainText(
                json.dumps(records, indent=2) if records else "No saved scans yet."
            )

        def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
            if self.worker is not None:
                self.worker.cancel()
            self.stop_monitoring()
            super().closeEvent(event)

    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
