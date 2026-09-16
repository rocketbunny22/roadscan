"""Allowlisted generic OBD-II transport over Linux SocketCAN and ISO-TP."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from time import monotonic
from typing import Any

from roadscan.errors import TransportError
from roadscan.transports.base import ObdTransport


class SocketCanTransport(ObdTransport):
    """Send generic OBD requests through a standard 11-bit SocketCAN interface.

    Requests use the functional OBD identifier ``0x7DF`` by default. Responses
    are accepted from the normal ECU range ``0x7E8`` through ``0x7EF`` and are
    reassembled from ISO-TP single, first, and consecutive frames. The transport
    sends ISO-TP flow-control frames only to complete an allowlisted request.
    """

    name = "SocketCAN OBD adapter"

    def __init__(
        self,
        channel: str,
        request_id: int = 0x7DF,
        response_ids: Collection[int] | None = None,
        flow_control_ids: Mapping[int, int] | None = None,
        pad_to_eight: bool = True,
        response_window_seconds: float = 0.05,
    ) -> None:
        self.channel = channel
        self.request_id = self._validate_standard_id(request_id, "request")
        self.response_ids = frozenset(
            self._validate_standard_id(identifier, "response")
            for identifier in (response_ids or range(0x7E8, 0x7F0))
        )
        if not self.response_ids:
            raise ValueError("At least one response identifier is required")
        self.flow_control_ids = {
            self._validate_standard_id(response_id, "response"): self._validate_standard_id(
                flow_control_id, "flow-control"
            )
            for response_id, flow_control_id in (flow_control_ids or {}).items()
        }
        self.pad_to_eight = pad_to_eight
        if response_window_seconds < 0:
            raise ValueError("Response window cannot be negative")
        self.response_window_seconds = response_window_seconds
        self._bus: Any | None = None
        self._can: Any | None = None

    @staticmethod
    def _validate_standard_id(identifier: int, label: str) -> int:
        if not 0 <= identifier <= 0x7FF:
            raise ValueError(f"{label.title()} identifier must be an 11-bit CAN ID")
        return identifier

    def connect(self) -> None:
        try:
            import can
        except ImportError as error:
            raise TransportError("python-can is required for SocketCAN") from error
        try:
            self._can = can
            self._bus = can.Bus(
                interface="socketcan",
                channel=self.channel,
                receive_own_messages=False,
                ignore_config=True,
            )
        except Exception as error:
            self.close()
            raise TransportError(
                f"Unable to open SocketCAN interface {self.channel}: {error}"
            ) from error

    def close(self) -> None:
        if self._bus is not None:
            bus = self._bus
            self._bus = None
            self._can = None
            try:
                bus.shutdown()
            except Exception as error:
                raise TransportError(
                    f"Could not close SocketCAN interface {self.channel}: {error}"
                ) from error
        self._can = None

    def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
        if self._bus is None or self._can is None:
            raise TransportError("SocketCAN adapter is not connected")
        if not payload or len(payload) > 7:
            raise TransportError("SocketCAN OBD requests must contain between 1 and 7 bytes")
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")

        self._drain_receive_queue()
        self._send_frame(self.request_id, bytes((len(payload),)) + payload)
        deadline = monotonic() + timeout_seconds
        collection_deadline: float | None = None
        completed: list[bytes] = []
        assemblies: dict[int, tuple[int, int, bytearray]] = {}

        while True:
            now = monotonic()
            active_deadline = (
                min(deadline, collection_deadline) if collection_deadline is not None else deadline
            )
            remaining = active_deadline - now
            if remaining <= 0:
                break
            try:
                message = self._bus.recv(remaining)
            except Exception as error:
                raise TransportError(f"Could not receive from {self.channel}: {error}") from error
            if message is None:
                break
            if message.is_error_frame or message.is_remote_frame:
                continue
            if message.is_extended_id or message.arbitration_id not in self.response_ids:
                continue

            result = self._consume_frame(message.arbitration_id, bytes(message.data), assemblies)
            if result is not None and self._matches_request(result, payload):
                completed.append(result)
                collection_deadline = monotonic() + self.response_window_seconds

        if assemblies:
            pending = ", ".join(f"0x{identifier:03X}" for identifier in assemblies)
            raise TransportError(f"Incomplete ISO-TP response from {pending}")
        return completed

    def _drain_receive_queue(self) -> None:
        assert self._bus is not None
        try:
            for _ in range(256):
                if self._bus.recv(0) is None:
                    break
        except Exception as error:
            raise TransportError(
                f"Could not clear stale frames from {self.channel}: {error}"
            ) from error

    @staticmethod
    def _matches_request(response: bytes, request: bytes) -> bool:
        if len(response) >= 3 and response[:2] == bytes((0x7F, request[0])):
            return True
        if not response or response[0] != request[0] + 0x40:
            return False
        return len(request) == 1 or len(response) > 1 and response[1] == request[1]

    def _consume_frame(
        self,
        response_id: int,
        data: bytes,
        assemblies: dict[int, tuple[int, int, bytearray]],
    ) -> bytes | None:
        if not data:
            raise TransportError(f"Empty CAN frame from 0x{response_id:03X}")
        frame_type = data[0] >> 4
        if frame_type == 0x0:
            length = data[0] & 0x0F
            if len(data) < length + 1:
                raise TransportError(f"Truncated ISO-TP single frame from 0x{response_id:03X}")
            return data[1 : length + 1]
        if frame_type == 0x1:
            if len(data) < 3:
                raise TransportError(f"Truncated ISO-TP first frame from 0x{response_id:03X}")
            expected_length = ((data[0] & 0x0F) << 8) + data[1]
            if expected_length <= 7:
                raise TransportError(f"Invalid ISO-TP first-frame length from 0x{response_id:03X}")
            assemblies[response_id] = (expected_length, 1, bytearray(data[2:]))
            flow_control_id = self.flow_control_ids.get(response_id, response_id - 8)
            if not 0 <= flow_control_id <= 0x7FF:
                raise TransportError(f"No flow-control CAN ID configured for 0x{response_id:03X}")
            self._send_frame(flow_control_id, b"\x30\x00\x00")
            return None
        if frame_type == 0x2:
            try:
                expected_length, next_sequence, assembled = assemblies[response_id]
            except KeyError as error:
                raise TransportError(
                    f"Unexpected ISO-TP consecutive frame from 0x{response_id:03X}"
                ) from error
            sequence = data[0] & 0x0F
            if sequence != next_sequence:
                raise TransportError(
                    f"ISO-TP sequence error from 0x{response_id:03X}: expected {next_sequence}, got {sequence}"
                )
            assembled.extend(data[1:])
            if len(assembled) >= expected_length:
                del assemblies[response_id]
                return bytes(assembled[:expected_length])
            assemblies[response_id] = (expected_length, (next_sequence + 1) & 0x0F, assembled)
            return None
        raise TransportError(f"Unsupported ISO-TP frame type from 0x{response_id:03X}")

    def _send_frame(self, arbitration_id: int, data: bytes) -> None:
        assert self._bus is not None and self._can is not None
        frame_data = data.ljust(8, b"\x00") if self.pad_to_eight else data
        try:
            self._bus.send(
                self._can.Message(
                    arbitration_id=arbitration_id,
                    data=frame_data,
                    is_extended_id=False,
                )
            )
        except Exception as error:
            raise TransportError(
                f"Could not send CAN frame 0x{arbitration_id:03X}: {error}"
            ) from error
