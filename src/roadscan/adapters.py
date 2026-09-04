"""Discovery helpers for USB serial OBD adapters."""

from __future__ import annotations

import re
from dataclasses import dataclass
from time import monotonic

_SUPPORTED_IDENTIFIERS = re.compile(
    r"\b(?:ELM327|STN\d{3,5}|OBDLINK|V-?LINKER|V-?GATE)\b", re.IGNORECASE
)


@dataclass(frozen=True)
class AdapterCandidate:
    device: str
    label: str
    baudrate: int = 38400
    identifier: str | None = None


def identify_serial_adapter(
    device: str, baudrate: int = 38400, timeout_seconds: float = 0.75
) -> str | None:
    """Return an adapter identifier only when a serial device answers ELM ATI."""
    try:
        import serial
    except ImportError:
        return None

    connection = None
    try:
        connection = serial.Serial(device, baudrate, timeout=0.1, write_timeout=0.5)
        connection.reset_input_buffer()
        connection.write(b"ATI\r")
        connection.flush()
        deadline = monotonic() + timeout_seconds
        data = bytearray()
        while monotonic() < deadline:
            data.extend(connection.read(128))
            if b">" in data:
                break
        lines = [
            line.strip(" >\t")
            for line in data.decode("ascii", errors="replace").replace("\r", "\n").splitlines()
        ]
        return next(
            (
                line
                for line in lines
                if line.upper() != "ATI" and _SUPPORTED_IDENTIFIERS.search(line)
            ),
            None,
        )
    except (OSError, serial.SerialException):
        return None
    finally:
        if connection is not None:
            try:
                connection.close()
            except (OSError, serial.SerialException):
                pass


def discover_serial_adapters() -> list[AdapterCandidate]:
    """Return serial devices that identify as supported OBD adapters."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []

    candidates: list[AdapterCandidate] = []
    for port in list_ports.comports():
        # pyserial also reports built-in UARTs such as ttyS0..ttyS31. A VID is
        # present for USB devices and keeps those unrelated interfaces out of
        # both the probe cycle and the GUI.
        if port.vid is None:
            continue
        metadata = " ".join(
            str(value or "")
            for value in (port.description, port.manufacturer, port.product, port.hwid)
        ).upper()
        # OBDLink USB adapters default to 115200; most generic ELM327 adapters
        # default to 38400. Try fallbacks because clone firmware varies.
        baudrates = (115200, 38400, 9600) if "OBDLINK" in metadata else (38400, 115200, 9600)
        for baudrate in baudrates:
            identifier = identify_serial_adapter(port.device, baudrate)
            if identifier is not None:
                candidates.append(
                    AdapterCandidate(
                        port.device,
                        f"{port.device} — {identifier}",
                        baudrate,
                        identifier,
                    )
                )
                break
    return sorted(
        {candidate.device: candidate for candidate in candidates}.values(),
        key=lambda item: item.device,
    )
