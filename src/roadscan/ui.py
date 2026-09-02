from __future__ import annotations

from roadscan.adapters import AdapterCandidate, discover_serial_adapters
from roadscan.errors import RoadScanError
from roadscan.service import DiagnosticService
from roadscan.transports.base import ObdTransport
from roadscan.transports.elm327 import Elm327Transport


def run_gui(transport: ObdTransport | None) -> int:
    try:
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

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("RoadScan — Read-only OBD-II diagnostics")
            self.resize(760, 560)
            self.transport = transport
            self.candidates: list[AdapterCandidate] = []
            root = QWidget()
            layout = QVBoxLayout(root)
            layout.addWidget(QLabel("RoadScan only performs read-only generic OBD-II diagnostics."))
            self.adapter_status = QLabel()
            self.adapter_picker = QComboBox()
            refresh = QPushButton("Refresh adapters")
            refresh.clicked.connect(self.refresh_adapters)
            adapter_row = QHBoxLayout()
            adapter_row.addWidget(self.adapter_picker)
            adapter_row.addWidget(refresh)
            layout.addWidget(self.adapter_status)
            layout.addLayout(adapter_row)
            self.output = QTextEdit(readOnly=True)
            self.scan_button = QPushButton("Run diagnostic scan")
            self.scan_button.clicked.connect(self.scan)
            layout.addWidget(self.scan_button)
            layout.addWidget(self.output)
            self.setCentralWidget(root)
            self.refresh_adapters()

        def refresh_adapters(self) -> None:
            self.adapter_picker.clear()
            if self.transport is not None:
                self.adapter_picker.addItem(self.transport.name)
                self.adapter_picker.setEnabled(False)
                self.adapter_status.setText("Using the adapter selected at launch.")
                self.scan_button.setEnabled(True)
                return
            self.candidates = discover_serial_adapters()
            for candidate in self.candidates:
                self.adapter_picker.addItem(candidate.label, candidate.device)
            found = len(self.candidates)
            self.adapter_picker.setEnabled(found > 0)
            self.scan_button.setEnabled(found > 0)
            if found == 0:
                self.adapter_status.setText(
                    "No USB serial adapters found. Connect one, then select Refresh adapters."
                )
                self.output.setPlainText(
                    "RoadScan searches USB serial devices at startup. An ELM327-compatible adapter is required."
                )
            elif found == 1:
                self.adapter_status.setText(
                    "One USB serial adapter found and selected. RoadScan will verify it when scanning."
                )
            else:
                self.adapter_status.setText(
                    f"{found} USB serial adapters found. Select the OBD adapter to continue."
                )

        def scan(self) -> None:
            active_transport = self.transport
            if active_transport is None:
                device = self.adapter_picker.currentData()
                if not device:
                    self.output.setPlainText("No USB adapter selected.")
                    return
                active_transport = Elm327Transport(device)
            try:
                with active_transport:
                    result = DiagnosticService(active_transport).scan()
                lines = [
                    f"Adapter: {result.adapter_name}",
                    f"VIN: {result.vin or 'Unavailable'}",
                    "",
                    "Live data:",
                ]
                lines.extend(
                    f"• {value.label}: {value.value} {value.unit or ''}"
                    for value in result.live_values
                )
                lines.append("\nTrouble codes:")
                lines.extend(
                    f"• {dtc.code} ({dtc.status}): {dtc.description}"
                    for dtc in result.trouble_codes
                ) or lines.append("• None")
                if result.warnings:
                    lines.append("\nWarnings:")
                    lines.extend(f"• {warning}" for warning in result.warnings)
                self.output.setPlainText("\n".join(lines))
            except RoadScanError as error:
                self.output.setPlainText(f"Scan failed: {error}")

    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
