from __future__ import annotations

import re
from time import monotonic

from roadscan.errors import TransportError
from roadscan.transports.base import ObdTransport


class Elm327Transport(ObdTransport):
    """ELM327-compatible serial transport. Sends only OBD requests from callers."""

    name = "ELM327 serial adapter"

    def __init__(self, port: str, baudrate: int = 38400) -> None:
        self.port = port
        self.baudrate = baudrate
        self._serial = None

    def connect(self) -> None:
        try:
            import serial
        except ImportError as error:
            raise TransportError("pyserial is required for a USB serial adapter") from error
        try:
            self._serial = serial.Serial(self.port, self.baudrate, timeout=0.2)
            for command in ("ATZ", "ATE0", "ATL0", "ATS0", "ATH0", "ATSP0"):
                self._command(command, timeout_seconds=3.0)
        except Exception as error:
            self.close()
            raise TransportError(f"Unable to initialize {self.port}: {error}") from error

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
        raw = self._command(payload.hex().upper(), timeout_seconds)
        normalized = re.sub(r"[^0-9A-Fa-f]", "", raw)
        if "NODATA" in raw.upper().replace(" ", ""):
            return []
        if len(normalized) % 2:
            raise TransportError(f"Malformed adapter response: {raw!r}")
        return [bytes.fromhex(normalized)] if normalized else []

    def _command(self, command: str, timeout_seconds: float) -> str:
        if self._serial is None:
            raise TransportError("Adapter is not connected")
        self._serial.reset_input_buffer()
        self._serial.write((command + "\r").encode("ascii"))
        self._serial.flush()
        deadline = monotonic() + timeout_seconds
        data = bytearray()
        while monotonic() < deadline:
            chunk = self._serial.read(128)
            data.extend(chunk)
            if b">" in data:
                return data.decode("ascii", errors="replace").replace(">", "")
        raise TransportError(f"Adapter timed out while processing {command}")

