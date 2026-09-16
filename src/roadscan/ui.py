from __future__ import annotations

import sqlite3
from dataclasses import asdict
from datetime import datetime
from queue import Empty, Queue
from threading import Event
from typing import Any

from roadscan.adapters import AdapterCandidate, discover_serial_adapters
from roadscan.errors import ClearCodesOutcomeUnknown, ProtocolError, RoadScanError
from roadscan.models import LiveValue, ScanResult
from roadscan.protocol import PID_LABELS, decode_live_value, positive_responses
from roadscan.service import DiagnosticService
from roadscan.storage import DEFAULT_HISTORY_PATH, ScanHistory
from roadscan.transports.base import ObdTransport
from roadscan.transports.elm327 import Elm327Transport


def _format_scan_time(value: object) -> str:
    if not value:
        return "Unknown date"
    try:
        parsed = datetime.fromisoformat(str(value)).astimezone()
    except ValueError:
        return str(value)
    return parsed.strftime("%b %d, %Y at %I:%M %p").replace(" 0", " ")


def format_history_label(record: dict[str, Any]) -> str:
    trouble_codes = record.get("trouble_codes")
    code_count = len(trouble_codes) if isinstance(trouble_codes, list) else 0
    vin = record.get("vin") or "VIN unavailable"
    code_label = "DTC" if code_count == 1 else "DTCs"
    return f"{_format_scan_time(record.get('started_at'))} — {vin} — {code_count} {code_label}"


def format_scan_record(
    record: dict[str, Any], *, monitoring: bool = False, show_started_at: bool = False
) -> str:
    lines: list[str] = []
    if show_started_at:
        lines.append(f"Scan: {_format_scan_time(record.get('started_at'))}")
    lines.extend(
        [
            f"Adapter: {record.get('adapter_name') or 'Unknown adapter'}",
            f"VIN: {record.get('vin') or 'Unavailable'}",
        ]
    )

    readiness = record.get("readiness")
    if isinstance(readiness, dict):
        incomplete = readiness.get("incomplete_monitors")
        incomplete_text = (
            ", ".join(str(monitor) for monitor in incomplete)
            if isinstance(incomplete, (list, tuple))
            else ""
        )
        lines.extend(
            [
                "",
                (
                    "Readiness: "
                    f"MIL {'ON' if readiness.get('mil_on') else 'off'}; "
                    f"{readiness.get('stored_dtc_count', 0)} stored DTC(s); "
                    f"{readiness.get('ignition_type') or 'unknown ignition type'}"
                ),
                f"Incomplete monitors: {incomplete_text or 'None'}",
            ]
        )

    lines.extend(["", "Live data (monitoring):" if monitoring else "Live data:"])
    live_values = record.get("live_values")
    live_value_count = 0
    if isinstance(live_values, list):
        for live_value in live_values:
            if not isinstance(live_value, dict):
                continue
            unit = live_value.get("unit")
            suffix = f" {unit}" if unit else ""
            lines.append(
                f"• {live_value.get('label') or live_value.get('key') or 'Unknown value'}: "
                f"{live_value.get('value', 'Unavailable')}{suffix}"
            )
            live_value_count += 1
    if not live_value_count:
        lines.append("• None")

    lines.extend(["", "Trouble codes:"])
    trouble_codes = record.get("trouble_codes")
    trouble_code_count = 0
    if isinstance(trouble_codes, list):
        for trouble_code in trouble_codes:
            if not isinstance(trouble_code, dict):
                continue
            description = trouble_code.get("description") or "No description available"
            status = trouble_code.get("status") or "unknown status"
            lines.append(
                f"• {trouble_code.get('code') or 'Unknown code'} ({status}): {description}"
            )
            trouble_code_count += 1
    if not trouble_code_count:
        lines.append("• None")

    warnings = record.get("warnings")
    if isinstance(warnings, list) and warnings:
        lines.extend(["", "Warnings:", *[f"• {warning}" for warning in warnings]])
    return "\n".join(lines)


def run_gui(transport: ObdTransport | None, save_history: bool = True) -> int:
    try:
        from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
        from PySide6.QtWidgets import (
            QApplication,
            QComboBox,
            QHBoxLayout,
            QInputDialog,
            QLabel,
            QMainWindow,
            QMessageBox,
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

    class ClearCodesWorker(QObject):
        progress = Signal(str)
        completed = Signal(object)
        failed = Signal(str)

        def __init__(
            self,
            active_transport: ObdTransport,
            confirmation: str,
            engine_off_confirmed: bool,
        ) -> None:
            super().__init__()
            self.transport = active_transport
            self.confirmation = confirmation
            self.engine_off_confirmed = engine_off_confirmed

        @Slot()
        def run(self) -> None:
            clear_acknowledged = False
            try:
                self.progress.emit("Running and saving the required pre-clear scan…")
                with self.transport:
                    service = DiagnosticService(self.transport)
                    pre_clear = service.scan(
                        on_progress=lambda message: self.progress.emit(f"Pre-clear: {message}")
                    )
                    pre_clear.warnings.append(
                        "Pre-clear safety snapshot; diagnostic information had not been cleared."
                    )
                    ScanHistory(DEFAULT_HISTORY_PATH).save(pre_clear)
                    self.progress.emit("Sending the confirmed Mode 04 request once…")
                    service.clear_trouble_codes(
                        pre_clear,
                        confirmation=self.confirmation,
                        engine_off_confirmed=self.engine_off_confirmed,
                    )
                    clear_acknowledged = True

                self.progress.emit("Clear acknowledged; running the verification scan…")
                with self.transport:
                    post_clear = DiagnosticService(self.transport).scan(
                        on_progress=lambda message: self.progress.emit(f"Verification: {message}")
                    )
                post_clear.warnings.append(
                    "Post-clear verification scan after an acknowledged Mode 04 request."
                )
                ScanHistory(DEFAULT_HISTORY_PATH).save(post_clear)
                self.completed.emit(post_clear)
            except ClearCodesOutcomeUnknown as error:
                self.failed.emit(str(error))
            except Exception as error:  # noqa: BLE001 - worker boundary must always signal completion
                if clear_acknowledged:
                    self.failed.emit(
                        f"The vehicle acknowledged code clearing, but verification failed: {error}"
                    )
                else:
                    self.failed.emit(f"Codes were not cleared: {error}")

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("RoadScan — OBD-II diagnostics")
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
            self.clear_worker: ClearCodesWorker | None = None
            self.clear_thread: QThread | None = None
            self.pending_scan: ObdTransport | None = None
            self.closing = False
            self.showing_history = False
            self.history_records: list[dict[str, Any]] = []
            self.worker_events: Queue[tuple[str, object]] = Queue()

            root = QWidget()
            layout = QVBoxLayout(root)
            layout.addWidget(
                QLabel(
                    "RoadScan performs read-only diagnostics. Code clearing is separately "
                    "guarded and requires confirmation."
                )
            )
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
            self.clear_button = QPushButton("Clear trouble codes")
            self.clear_button.setEnabled(False)
            self.clear_button.setToolTip(
                "Requires a successful scan, local audit history, and typed confirmation"
            )
            self.clear_button.clicked.connect(self.confirm_clear_codes)
            self.history_button = QPushButton("Show history")
            self.history_button.clicked.connect(self.toggle_history)
            actions.addWidget(self.scan_button)
            actions.addWidget(self.monitor_button)
            actions.addWidget(self.clear_button)
            actions.addWidget(self.history_button)
            layout.addLayout(actions)
            history_row = QHBoxLayout()
            self.history_label = QLabel("Saved scan:")
            self.history_picker = QComboBox()
            self.history_picker.setAccessibleName("Saved scan")
            self.history_picker.currentIndexChanged.connect(self.show_selected_history)
            self.history_label.hide()
            self.history_picker.hide()
            history_row.addWidget(self.history_label)
            history_row.addWidget(self.history_picker)
            layout.addLayout(history_row)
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
            if self.clear_worker is not None:
                return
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
            self.leave_history_view()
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
            self.clear_button.setEnabled(False)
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
            self.clear_button.setEnabled(save_history)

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
            self.clear_button.setEnabled(False)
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
                "clear_progress": lambda value: self.status.setText(str(value)),
                "clear_completed": self.clear_completed,
                "clear_failed": lambda value: self.clear_failed(str(value)),
                "clear_finished": lambda _: self.clear_finished(),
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
            self.clear_button.setEnabled(self.last_result is not None and save_history)
            if self.pending_scan is not None and not self.closing:
                active = self.pending_scan
                self.pending_scan = None
                self.start_scan(active)

        def confirm_clear_codes(self) -> None:
            if self.worker is not None or self.clear_worker is not None:
                return
            if self.poller is not None:
                self.status.setText("Stop live monitoring before clearing trouble codes.")
                return
            if self.last_result is None or self.active_transport is None:
                self.status.setText("Run a diagnostic scan before clearing trouble codes.")
                return
            if not save_history:
                self.status.setText("Code clearing is unavailable without local audit history.")
                return

            confirmation, accepted = QInputDialog.getText(
                self,
                "Clear emissions-related diagnostic information",
                "This does not repair the underlying fault. It can erase stored and pending "
                "codes, freeze-frame data, and readiness results; permanent codes may remain.\n\n"
                "Park safely, turn the engine OFF, and leave the ignition ON. A fresh pre-clear "
                "scan and a verification scan will be saved locally.\n\n"
                "Type CLEAR to confirm:",
            )
            if not accepted:
                self.status.setText("Code clearing cancelled.")
                return
            if confirmation != DiagnosticService.clear_confirmation:
                QMessageBox.warning(
                    self,
                    "Codes not cleared",
                    "Confirmation did not exactly match CLEAR. No command was sent.",
                )
                self.status.setText("Codes were not cleared: exact confirmation is required.")
                return
            self.start_clear_codes(
                self.active_transport,
                confirmation=confirmation,
                engine_off_confirmed=True,
            )

        def start_clear_codes(
            self,
            active: ObdTransport,
            *,
            confirmation: str,
            engine_off_confirmed: bool,
        ) -> None:
            self.leave_history_view()
            self.clear_worker = ClearCodesWorker(
                active,
                confirmation=confirmation,
                engine_off_confirmed=engine_off_confirmed,
            )
            self.clear_thread = QThread(self)
            self.clear_worker.moveToThread(self.clear_thread)
            self.clear_thread.started.connect(self.clear_worker.run)
            self.clear_worker.progress.connect(
                lambda message: self.worker_events.put(("clear_progress", message))
            )
            self.clear_worker.completed.connect(
                lambda result: self.worker_events.put(("clear_completed", result))
            )
            self.clear_worker.failed.connect(
                lambda message: self.worker_events.put(("clear_failed", message))
            )
            self.clear_worker.completed.connect(self.clear_thread.quit)
            self.clear_worker.failed.connect(self.clear_thread.quit)
            self.clear_thread.finished.connect(self.clear_worker.deleteLater)
            self.clear_thread.finished.connect(
                lambda: self.worker_events.put(("clear_finished", None))
            )
            self.scan_button.setEnabled(False)
            self.monitor_button.setEnabled(False)
            self.clear_button.setEnabled(False)
            self.clear_button.setText("Clearing codes…")
            self.status.setText("Starting guarded code-clearing workflow…")
            self.clear_thread.start()

        @Slot(object)
        def clear_completed(self, result: ScanResult) -> None:
            self.last_result = result
            self.live_values = {}
            for value in result.live_values:
                self.live_values.setdefault(value.key, []).append(value)
            self.render_result()
            count = len(result.trouble_codes)
            self.status.setText(
                "Clear request acknowledged. Verification found "
                f"{count} remaining diagnostic trouble code(s)."
            )

        @Slot(str)
        def clear_failed(self, message: str) -> None:
            self.status.setText(message)
            QMessageBox.warning(self, "Code-clearing result", message)

        @Slot()
        def clear_finished(self) -> None:
            self.clear_worker = None
            self.clear_thread = None
            self.clear_button.setText("Clear trouble codes")
            self.scan_button.setEnabled(True)
            self.monitor_button.setEnabled(self.last_result is not None and bool(self.live_values))
            self.clear_button.setEnabled(self.last_result is not None and save_history)

        def render_result(self, monitoring: bool = False) -> None:
            if self.last_result is None or self.showing_history:
                return
            record = self.last_result.as_dict()
            record["live_values"] = [
                asdict(value) for values in self.live_values.values() for value in values
            ]
            self.output.setPlainText(format_scan_record(record, monitoring=monitoring))

        def leave_history_view(self) -> None:
            self.showing_history = False
            self.history_button.setText("Show history")
            self.history_label.hide()
            self.history_picker.hide()

        def show_current_scan(self) -> None:
            self.leave_history_view()
            if self.last_result is not None:
                self.render_result(monitoring=self.poller is not None)
                self.status.setText("Showing the current session's latest scan.")
            else:
                self.output.setPlainText("No scan has been run in this session yet.")
                self.status.setText("Showing the current session. No scan has been run yet.")

        def toggle_history(self) -> None:
            if self.showing_history:
                self.show_current_scan()
            else:
                self.show_history()

        def show_history(self) -> None:
            try:
                records = ScanHistory(DEFAULT_HISTORY_PATH).list()
            except (OSError, sqlite3.Error, ValueError) as error:
                self.output.setPlainText(f"Could not load scan history: {error}")
                return
            self.showing_history = True
            self.history_records = records
            self.history_button.setText("Back to current scan")
            self.history_picker.blockSignals(True)
            self.history_picker.clear()
            for index, record in enumerate(records):
                self.history_picker.addItem(format_history_label(record), index)
            self.history_picker.blockSignals(False)
            self.history_label.setVisible(bool(records))
            self.history_picker.setVisible(bool(records))
            if records:
                self.history_picker.setCurrentIndex(0)
                self.show_selected_history(0)
            else:
                self.output.setPlainText("No saved scans yet.")
                self.status.setText("No scans are stored in local history yet.")

        @Slot(int)
        def show_selected_history(self, index: int) -> None:
            if not self.showing_history or not 0 <= index < len(self.history_records):
                return
            self.output.setPlainText(
                format_scan_record(self.history_records[index], show_started_at=True)
            )
            self.status.setText(
                f"Showing saved scan {index + 1} of {len(self.history_records)}. "
                "History is stored locally."
            )

        def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
            self.closing = True
            self.pending_scan = None
            if self.worker is not None:
                self.worker.cancel()
            self.stop_monitoring()
            for thread in (self.thread, self.poll_thread, self.clear_thread):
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
