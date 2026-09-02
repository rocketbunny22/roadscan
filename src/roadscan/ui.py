from __future__ import annotations

from roadscan.service import DiagnosticService
from roadscan.transports.base import ObdTransport


def run_gui(transport: ObdTransport | None) -> int:
    try:
        from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QTextEdit, QVBoxLayout, QWidget
    except ImportError as error:
        raise RuntimeError("Install PySide6 to launch the desktop dashboard") from error

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("RoadScan — Read-only OBD-II diagnostics")
            self.resize(760, 560)
            root = QWidget()
            layout = QVBoxLayout(root)
            layout.addWidget(QLabel("RoadScan only performs read-only generic OBD-II diagnostics."))
            self.output = QTextEdit(readOnly=True)
            button = QPushButton("Run diagnostic scan")
            button.setEnabled(transport is not None)
            button.clicked.connect(self.scan)
            layout.addWidget(button)
            layout.addWidget(self.output)
            self.setCentralWidget(root)
            if transport is None:
                self.output.setPlainText("Choose --demo or provide --serial-port to connect an ELM327 adapter.")

        def scan(self) -> None:
            assert transport is not None
            try:
                with transport:
                    result = DiagnosticService(transport).scan()
                lines = [f"Adapter: {result.adapter_name}", f"VIN: {result.vin or 'Unavailable'}", "", "Live data:"]
                lines.extend(f"• {value.label}: {value.value} {value.unit or ''}" for value in result.live_values)
                lines.append("\nTrouble codes:")
                lines.extend(
                    f"• {dtc.code} ({dtc.status}): {dtc.description}"
                    for dtc in result.trouble_codes
                ) or lines.append("• None")
                if result.warnings:
                    lines.append("\nWarnings:")
                    lines.extend(f"• {warning}" for warning in result.warnings)
                self.output.setPlainText("\n".join(lines))
            except Exception as error:
                self.output.setPlainText(f"Scan failed: {error}")

    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
