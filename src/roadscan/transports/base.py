from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Self


class ObdTransport(ABC):
    """A byte-oriented generic OBD-II request/response transport."""

    name = "Unknown transport"

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
        """Send an OBD request and return normalized ECU response payloads."""

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
