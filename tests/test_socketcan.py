from __future__ import annotations

from collections import deque

import can
import pytest

from roadscan.errors import TransportError
from roadscan.transports.socketcan import SocketCanTransport


class FakeBus:
    def __init__(self, frames: list[can.Message]) -> None:
        self.frames = deque(frames)
        self.sent: list[can.Message] = []
        self.closed = False

    def send(self, message: can.Message) -> None:
        self.sent.append(message)

    def recv(self, _: float) -> can.Message | None:
        return self.frames.popleft() if self.frames else None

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
    assert bytes(bus.sent[0].data) == bytes.fromhex("02010C")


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
        (0x7DF, bytes.fromhex("020902")),
        (0x7E0, bytes.fromhex("300000")),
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
