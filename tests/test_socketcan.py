from __future__ import annotations

from collections import deque

import can
import pytest

from roadscan.errors import TransportError
from roadscan.transports import socketcan as socketcan_module
from roadscan.transports.socketcan import SocketCanTransport


class FakeBus:
    def __init__(self, frames: list[can.Message]) -> None:
        self.frames = deque(frames)
        self.sent: list[can.Message] = []
        self.closed = False
        self.armed = False

    def send(self, message: can.Message) -> None:
        self.sent.append(message)
        self.armed = True

    def recv(self, _: float) -> can.Message | None:
        return self.frames.popleft() if self.armed and self.frames else None

    def shutdown(self) -> None:
        self.closed = True


def frame(identifier: int, data: bytes) -> can.Message:
    return can.Message(arbitration_id=identifier, data=data, is_extended_id=False)


def connected_transport(frames: list[can.Message]) -> tuple[SocketCanTransport, FakeBus]:
    transport = SocketCanTransport("vcan0", response_window_seconds=0)
    bus = FakeBus(frames)
    transport._bus = bus
    transport._can = can
    return transport, bus


def test_sends_single_frame_request_and_receives_a_response() -> None:
    transport, bus = connected_transport([frame(0x7E8, bytes.fromhex("04410C1AF8"))])

    assert transport.request(bytes.fromhex("010C")) == [bytes.fromhex("410C1AF8")]
    assert bus.sent[0].arbitration_id == 0x7DF
    assert bytes(bus.sent[0].data) == bytes.fromhex("02010C0000000000")


def test_sends_parameterless_mode04_request_and_receives_acknowledgement() -> None:
    transport, bus = connected_transport([frame(0x7E8, bytes.fromhex("0144"))])

    assert transport.request(b"\x04") == [b"\x44"]
    assert bytes(bus.sent[0].data) == bytes.fromhex("0104000000000000")


def test_reassembles_multiframe_response_and_sends_flow_control() -> None:
    response = bytes.fromhex("490201314847434D383236333341303034333532")
    frames = [
        frame(0x7E8, bytes((0x10, len(response))) + response[:6]),
        frame(0x7E8, bytes((0x21,)) + response[6:13]),
        frame(0x7E8, bytes((0x22,)) + response[13:]),
    ]
    transport, bus = connected_transport(frames)

    assert transport.request(bytes.fromhex("0902")) == [response]
    assert [(message.arbitration_id, bytes(message.data)) for message in bus.sent] == [
        (0x7DF, bytes.fromhex("0209020000000000")),
        (0x7E0, bytes.fromhex("3000000000000000")),
    ]


def test_ignores_unrelated_frames() -> None:
    transport, _ = connected_transport(
        [frame(0x123, bytes.fromhex("04410CFFFF")), frame(0x7E8, bytes.fromhex("04410C1AF8"))]
    )

    assert transport.request(bytes.fromhex("010C")) == [bytes.fromhex("410C1AF8")]


def test_rejects_invalid_isotp_sequence() -> None:
    transport, _ = connected_transport(
        [
            frame(0x7E8, bytes.fromhex("100A490201313233")),
            frame(0x7E8, bytes.fromhex("2241424344454647")),
        ]
    )

    with pytest.raises(TransportError, match="sequence error"):
        transport.request(bytes.fromhex("0902"))


def test_connect_uses_socketcan_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = FakeBus([])
    calls: list[dict[str, object]] = []

    def bus_factory(**kwargs: object) -> FakeBus:
        calls.append(kwargs)
        return bus

    monkeypatch.setattr(can, "Bus", bus_factory)
    transport = SocketCanTransport("can0")
    transport.connect()
    transport.close()

    assert calls == [
        {
            "interface": "socketcan",
            "channel": "can0",
            "receive_own_messages": False,
            "ignore_config": True,
        }
    ]
    assert bus.closed


def test_ignores_stale_and_mismatched_responses() -> None:
    transport, bus = connected_transport(
        [frame(0x7E8, bytes.fromhex("0341055A")), frame(0x7E8, bytes.fromhex("04410C1AF8"))]
    )
    bus.armed = True
    assert bus.recv(0) is not None
    bus.armed = False

    assert transport.request(bytes.fromhex("010C")) == [bytes.fromhex("410C1AF8")]


def test_receive_errors_are_wrapped() -> None:
    class BrokenBus(FakeBus):
        def recv(self, timeout: float) -> can.Message | None:
            if timeout == 0:
                return None
            raise can.CanOperationError("interface went down")

    transport = SocketCanTransport("vcan0")
    transport._bus = BrokenBus([])
    transport._can = can
    with pytest.raises(TransportError, match="Could not receive"):
        transport.request(bytes.fromhex("010C"))


def test_stale_matching_response_is_drained() -> None:
    class StaleBus(FakeBus):
        def __init__(self) -> None:
            super().__init__([frame(0x7E8, bytes.fromhex("04410C1AF8"))])
            self.stale = frame(0x7E8, bytes.fromhex("04410CFFFF"))

        def recv(self, timeout: float) -> can.Message | None:
            if timeout == 0 and self.stale is not None:
                stale, self.stale = self.stale, None
                return stale
            return super().recv(timeout)

    transport = SocketCanTransport("vcan0", response_window_seconds=0)
    bus = StaleBus()
    transport._bus = bus
    transport._can = can
    assert transport.request(bytes.fromhex("010C")) == [bytes.fromhex("410C1AF8")]


def test_response_window_expires_on_busy_bus(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]

    class BusyBus(FakeBus):
        def recv(self, timeout: float) -> can.Message | None:
            if not self.armed:
                return None
            clock[0] += min(timeout, 0.01)
            if self.frames:
                return self.frames.popleft()
            return frame(0x123, b"\x00")

    monkeypatch.setattr(socketcan_module, "monotonic", lambda: clock[0])
    transport = SocketCanTransport("vcan0", response_window_seconds=0.05)
    bus = BusyBus([frame(0x7E8, bytes.fromhex("04410C1AF8"))])
    transport._bus = bus
    transport._can = can

    assert transport.request(bytes.fromhex("010C"), timeout_seconds=2) == [
        bytes.fromhex("410C1AF8")
    ]
    assert clock[0] < 0.1
