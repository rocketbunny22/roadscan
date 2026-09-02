"""Discovery helpers for USB serial OBD adapters."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AdapterCandidate:
    device: str
    label: str


def discover_serial_adapters() -> list[AdapterCandidate]:
    """Return USB serial devices that may be ELM327-compatible adapters.

    A USB serial bridge cannot be identified as an OBD adapter with certainty
    until it answers ELM327 initialization commands. The UI therefore labels
    candidates honestly and lets the connection attempt confirm compatibility.
    """
    try:
        from serial.tools import list_ports
    except ImportError:
        return []

    candidates: list[AdapterCandidate] = []
    for port in list_ports.comports():
        description = (port.description or "").strip()
        manufacturer = (port.manufacturer or "").strip()
        product = (port.product or "").strip()
        details = " — ".join(part for part in (description, manufacturer, product) if part)
        label = f"{port.device} — {details or 'USB serial device'}"
        candidates.append(AdapterCandidate(port.device, label))
    return sorted(
        {candidate.device: candidate for candidate in candidates}.values(),
        key=lambda item: item.device,
    )
