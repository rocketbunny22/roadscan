from __future__ import annotations

import re
from time import monotonic

from roadscan.errors import TransportError
from roadscan.transports.base import ObdTransport


class Elm327Transport(ObdTransport):
    """ELM327-compatible serial transport. Sends only OBD requests from callers."""

    name = "ELM327 serial adapter"
    protocol_search_timeout_seconds = 15.0
    recovery_timeout_seconds = 2.0

    def __init__(
        self, port: str, baudrate: int = 38400, adapter_identifier: str | None = None
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self.name = (
            f"{adapter_identifier} serial adapter" if adapter_identifier else type(self).name
        )
        self._serial = None
        self._protocol_ready = False

    def connect(self) -> None:
        try:
            import serial
        except ImportError as error:
            raise TransportError("pyserial is required for a USB serial adapter") from error
        try:
            self._protocol_ready = False
            self._serial = serial.Serial(self.port, self.baudrate, timeout=0.2)
            # Preserve line endings: they delimit replies from separate ECUs.
            for command in ("ATZ", "ATE0", "ATL1", "ATS0", "ATH0", "ATSP0"):
                response = self._command(command, timeout_seconds=3.0)
                if (command == "ATZ" and response.strip() in {"", "?"}) or (
                    command != "ATZ" and "OK" not in response.upper()
                ):
                    detail = response.strip() or "empty response"
                    raise TransportError(f"Adapter rejected {command}: {detail}")
        except Exception as error:
            self.close()
            raise TransportError(f"Unable to initialize {self.port}: {error}") from error

    def close(self) -> None:
        self._protocol_ready = False
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")
        # ATSP0 defers automatic protocol detection until the first OBD request.
        # That search legitimately takes longer than an established connection.
        effective_timeout = (
            timeout_seconds
            if self._protocol_ready
            else max(timeout_seconds, self.protocol_search_timeout_seconds)
        )
        raw = self._command(payload.hex().upper(), effective_timeout)
        responses = self._parse_obd_response(raw)
        self._protocol_ready = True
        return responses

    @staticmethod
    def _parse_obd_response(raw: str) -> list[bytes]:
        """Normalize ELM response lines while retaining distinct ECU replies."""
        cleaned = raw.upper().replace("\r", "\n")
        cleaned = re.sub(r"SEARCHING\.*", "", cleaned)
        status_text = re.sub(r"[^A-Z]", "", cleaned)
        statuses = {
            "STOPPED": "STOPPED",
            "UNABLETOCONNECT": "UNABLE TO CONNECT",
            "BUSINITERROR": "BUS INIT ERROR",
            "CANERROR": "CAN ERROR",
            "BUFFERFULL": "BUFFER FULL",
            "DATAERROR": "DATA ERROR",
            "LVRESET": "LOW-VOLTAGE RESET",
        }
        for status, display in statuses.items():
            if status in status_text:
                raise TransportError(f"Adapter reported {display}")

        responses: list[bytes] = []
        indexed = bytearray()
        next_index: int | None = None
        indexed_length: int | None = None

        def finish_indexed_response() -> None:
            nonlocal indexed_length, next_index
            if not indexed:
                return
            if indexed_length is not None and len(indexed) != indexed_length:
                raise TransportError(
                    f"Indexed adapter response declared {indexed_length} bytes "
                    f"but returned {len(indexed)}: {raw!r}"
                )
            responses.append(bytes(indexed))
            indexed.clear()
            indexed_length = None
            next_index = None

        for line in cleaned.splitlines():
            stripped = line.strip()
            if not stripped or re.sub(r"\s+", "", stripped) == "NODATA":
                continue
            if re.fullmatch(r"[0-9A-F]{3}", stripped):
                finish_indexed_response()
                indexed_length = int(stripped, 16)
                continue
            match = re.fullmatch(r"([0-9A-F]):\s*([0-9A-F\s]+)", stripped)
            if match:
                index = int(match.group(1), 16)
                if index == 0:
                    finish_indexed_response()
                    next_index = 0
                if next_index is None or index != next_index:
                    raise TransportError(f"Out-of-order indexed adapter response: {raw!r}")
                fragment = re.sub(r"\s+", "", match.group(2))
                if len(fragment) % 2:
                    raise TransportError(f"Malformed indexed adapter response: {raw!r}")
                indexed.extend(bytes.fromhex(fragment))
                next_index = (index + 1) & 0x0F
                continue
            if indexed:
                finish_indexed_response()
            if indexed_length is not None:
                raise TransportError(f"Missing indexed adapter response: {raw!r}")
            normalized = re.sub(r"\s+", "", stripped)
            if not normalized:
                continue
            if not re.fullmatch(r"[0-9A-F]+", normalized):
                raise TransportError(f"Malformed adapter response: {raw!r}")
            if len(normalized) % 2:
                raise TransportError(f"Malformed adapter response: {raw!r}")
            responses.append(bytes.fromhex(normalized))
        finish_indexed_response()
        if indexed_length is not None:
            raise TransportError(f"Missing indexed adapter response: {raw!r}")
        return responses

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
        if not self._interrupt_and_resynchronize():
            self.close()
            raise TransportError(
                f"Adapter timed out while processing {command} and could not resynchronize"
            )
        raise TransportError(f"Adapter timed out while processing {command}")

    def _interrupt_and_resynchronize(self) -> bool:
        """Stop a timed-out ELM command and consume its prompt before another request."""
        if self._serial is None:
            return False
        try:
            self._serial.write(b"\x03")
            self._serial.flush()
            deadline = monotonic() + self.recovery_timeout_seconds
            while monotonic() < deadline:
                if b">" in self._serial.read(128):
                    return True
        except Exception:  # noqa: BLE001 - recovery must preserve the original timeout
            return False
        return False
