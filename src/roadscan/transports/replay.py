from __future__ import annotations

from roadscan.errors import TransportError
from roadscan.transports.base import ObdTransport


class ReplayTransport(ObdTransport):
    """Deterministic transport for demos and protocol tests."""

    name = "Recorded vehicle session"

    def __init__(self, responses: dict[bytes, list[bytes]]) -> None:
        self._responses = responses
        self.connected = False

    def connect(self) -> None:
        self.connected = True

    def close(self) -> None:
        self.connected = False

    def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
        if not self.connected:
            raise TransportError("Replay adapter is not connected")
        try:
            return self._responses[payload]
        except KeyError as error:
            raise TransportError(f"No recorded response for {payload.hex().upper()}") from error

