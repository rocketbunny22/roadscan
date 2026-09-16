from __future__ import annotations

from roadscan.errors import SafetyError


class ReadOnlyPolicy:
    """Permits only generic, non-mutating OBD-II services used by this application."""

    allowed_services = frozenset({0x01, 0x03, 0x07, 0x09, 0x0A})

    def validate(self, request: bytes) -> None:
        if not request:
            raise SafetyError("Empty diagnostic request is not permitted")
        if request[0] not in self.allowed_services:
            raise SafetyError(f"OBD service 0x{request[0]:02X} is disabled in read-only mode")


class ClearCodesPolicy:
    """Permit only the parameterless generic OBD clear-information request."""

    request = b"\x04"

    def validate(self, request: bytes) -> None:
        if request != self.request:
            raise SafetyError("The code-clearing policy permits only the exact Mode 04 request")
