from __future__ import annotations

import json
import sqlite3
from queue import Empty, Queue
from threading import Event

from roadscan.adapters import AdapterCandidate, discover_serial_adapters
from roadscan.errors import ProtocolError, RoadScanError
from roadscan.models import LiveValue, ScanResult
from roadscan.protocol import PID_LABELS, decode_live_value, positive_responses
from roadscan.service import DiagnosticService
from roadscan.storage import DEFAULT_HISTORY_PATH, ScanHistory
from roadscan.transports.base import ObdTransport
from roadscan.transports.elm327 import Elm327Transport


def run_gui(transport: ObdTransport | None, save_history: bool = True) -> int:
    try:
        from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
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

        def __init__(self, active_transport: ObdTransport, persist_result: bool) -> None:
            super().__init__()
            self.transport = active_transport
            self.cancelled = Event()
            self.persist_result = persist_result

        def cancel(self) -> None:
            self.cancelled.set()

        @Slot()
        def run(self) -> None:
            try:
                with self.transport:
                    result = DiagnosticService(self.transport).scan(
                        on_progress=self.progress.emit, cancelled=self.cancelled.is_set
                    )
                if self.persist_result:
                    try:
                        ScanHistory(DEFAULT_HISTORY_PATH).save(result)
                    except (OSError, sqlite3.Error) as error:
                        result.warnings.append(f"Could not save local scan history: {error}")
                self.completed.emit(result)
            except Exception as error:  # noqa: BLE001 - worker boundary must always signal completion
                self.failed.emit(str(error))

    class PollWorker(QObject):
        values_received = Signal(object)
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
                                responses = positive_responses(
                                    service.request(bytes((0x01, pid))), 0x01
                                )
                                values = {
                                    decode_live_value(pid, response)
                                    for response in responses
                                    if response[:2] == bytes((0x41, pid))
                                }
                                if values:
                                    self.values_received.emit(
                                        sorted(values, key=lambda value: str(value.value))
                                    )
                            except ProtocolError:
                                continue
                        self.stop_requested.wait(0.5)
            except Exception as error:  # noqa: BLE001 - worker boundary must always stop its thread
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
            self.live_values: dict[str, list[LiveValue]] = {}
            self.candidates: list[AdapterCandidate] = []
            self.worker: ScanWorker | None = None
            self.thread: QThread | None = None
            self.poller: PollWorker | None = None
            self.poll_thread: QThread | None = None
            self.pending_scan: ObdTransport | None = None
            self.closing = False
            self.worker_events: Queue[tuple[str, object]] = Queue()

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
            self.event_timer = QTimer(self)
            self.event_timer.timeout.connect(self.process_worker_events)
            self.event_timer.start(20)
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
                self.picker.addItem(candidate.label, candidate)
            self.picker.setEnabled(bool(self.candidates))
            self.scan_button.setEnabled(bool(self.candidates))
            self.status.setText(
                "No compatible USB OBD adapter found. Connect one, then select Refresh adapters."
                if not self.candidates
                else f"{len(self.candidates)} compatible USB OBD adapter(s) found."
            )

        def selected_transport(self) -> ObdTransport | None:
            if self.transport is not None:
                return self.transport
            candidate = self.picker.currentData()
            return (
                Elm327Transport(candidate.device, candidate.baudrate, candidate.identifier)
                if isinstance(candidate, AdapterCandidate)
                else None
            )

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
            if self.poller is not None:
                self.pending_scan = active
                self.stop_monitoring()
                self.status.setText("Stopping live monitoring before the scan…")
                return
            self.start_scan(active)

        def start_scan(self, active: ObdTransport) -> None:
            self.active_transport = active
            self.live_values.clear()
            self.worker = ScanWorker(active, save_history)
            self.thread = QThread(self)
            self.worker.moveToThread(self.thread)
            self.thread.started.connect(self.worker.run)
            self.worker.progress.connect(
                lambda message: self.worker_events.put(("scan_progress", message))
            )
            self.worker.completed.connect(
                lambda result: self.worker_events.put(("scan_completed", result))
            )
            self.worker.failed.connect(
                lambda message: self.worker_events.put(("scan_failed", message))
            )
            self.worker.completed.connect(self.thread.quit)
            self.worker.failed.connect(self.thread.quit)
            self.thread.finished.connect(self.worker.deleteLater)
            self.thread.finished.connect(lambda: self.worker_events.put(("scan_finished", None)))
            self.scan_button.setText("Cancel scan")
            self.monitor_button.setEnabled(False)
            self.status.setText("Starting read-only scan…")
            self.thread.start()

        @Slot(object)
        def scan_completed(self, result: ScanResult) -> None:
            self.last_result = result
            self.live_values = {}
            for value in result.live_values:
                self.live_values.setdefault(value.key, []).append(value)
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
            self.poller.values_received.connect(
                lambda values: self.worker_events.put(("live_values", values))
            )
            self.poller.failed.connect(
                lambda message: self.worker_events.put(("poll_failed", message))
            )
            self.poller.stopped.connect(self.poll_thread.quit)
            self.poll_thread.finished.connect(self.poller.deleteLater)
            self.poll_thread.finished.connect(
                lambda: self.worker_events.put(("poll_finished", None))
            )
            self.monitor_button.setText("Stop live monitoring")
            self.status.setText("Live monitoring is running in the background.")
            self.poll_thread.start()

        def stop_monitoring(self) -> None:
            if self.poller is not None:
                self.poller.stop()
                self.monitor_button.setEnabled(False)

        @Slot(str)
        def poll_failed(self, message: str) -> None:
            self.status.setText(f"Live monitoring stopped: {message}")

        def process_worker_events(self) -> None:
            handlers = {
                "scan_progress": lambda value: self.status.setText(str(value)),
                "scan_completed": self.scan_completed,
                "scan_failed": lambda value: self.scan_failed(str(value)),
                "scan_finished": lambda _: self.scan_finished(),
                "live_values": self.live_values_received,
                "poll_failed": lambda value: self.poll_failed(str(value)),
                "poll_finished": lambda _: self.poll_finished(),
            }
            while True:
                try:
                    event, value = self.worker_events.get_nowait()
                except Empty:
                    return
                handlers[event](value)

        @Slot(object)
        def live_values_received(self, values: list[LiveValue]) -> None:
            # Replace the complete PID sample so old readings do not accumulate.
            self.live_values[values[0].key] = values
            self.render_result(monitoring=True)

        @Slot()
        def poll_finished(self) -> None:
            self.poller = None
            self.poll_thread = None
            self.monitor_button.setText("Start live monitoring")
            self.monitor_button.setEnabled(self.last_result is not None and bool(self.live_values))
            if self.pending_scan is not None and not self.closing:
                active = self.pending_scan
                self.pending_scan = None
                self.start_scan(active)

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
                for values in self.live_values.values()
                for value in values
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
            self.closing = True
            self.pending_scan = None
            if self.worker is not None:
                self.worker.cancel()
            self.stop_monitoring()
            for thread in (self.thread, self.poll_thread):
                if thread is not None and thread.isRunning():
                    thread.quit()
                    if not thread.wait(30_000):
                        self.closing = False
                        self.status.setText("Waiting for the active adapter operation to finish…")
                        event.ignore()
                        return
            super().closeEvent(event)

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
