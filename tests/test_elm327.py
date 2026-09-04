import pytest
import serial

from roadscan.errors import TransportError
from roadscan.transports import elm327 as elm327_module
from roadscan.transports.elm327 import Elm327Transport


def test_parses_single_and_multiple_ecu_responses() -> None:
    assert Elm327Transport._parse_obd_response("SEARCHING...\r41 0C 1A F8\r") == [
        bytes.fromhex("410C1AF8")
    ]
    assert Elm327Transport._parse_obd_response("410C1AF8\r410C1B00\r") == [
        bytes.fromhex("410C1AF8"),
        bytes.fromhex("410C1B00"),
    ]


def test_no_data_is_an_empty_response() -> None:
    assert Elm327Transport._parse_obd_response("NO DATA\r") == []


def test_parses_indexed_multiline_response() -> None:
    assert Elm327Transport._parse_obd_response(
        "0: 49 02 01 31 48 47 43 4D\r1: 38 32 36 33 33 41 30 30\r2: 34 33 35 32\r"
    ) == [bytes.fromhex("490201314847434D383236333341303034333532")]


def test_parses_can_multiline_response_with_hex_length_header() -> None:
    assert Elm327Transport._parse_obd_response(
        "014\r0: 49 02 01 31 44 34\r1: 47 50 30 30 52 35 35\r2: 42 31 32 33 34 35 36\r"
    ) == [bytes.fromhex("4902013144344750303052353542313233343536")]


def test_indexed_response_length_must_match_payload() -> None:
    with pytest.raises(TransportError, match="declared 20 bytes but returned 6"):
        Elm327Transport._parse_obd_response("014\r0: 49 02 01 31 44 34\r")


@pytest.mark.parametrize("raw", ["STOPPED\r", "41 0C 1AF\r", "GARBAGE\r", "014\r"])
def test_adapter_errors_and_malformed_data_are_rejected(raw: str) -> None:
    with pytest.raises(TransportError):
        Elm327Transport._parse_obd_response(raw)


def test_request_returns_each_ecu_response(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = Elm327Transport("/dev/ttyUSB0")
    monkeypatch.setattr(transport, "_command", lambda *_: "410C1AF8\r410C1B00\r")
    assert transport.request(bytes.fromhex("010C")) == [
        bytes.fromhex("410C1AF8"),
        bytes.fromhex("410C1B00"),
    ]


def test_discovered_identifier_is_used_as_transport_name() -> None:
    transport = Elm327Transport("/dev/ttyUSB0", 115200, "ELM327 v1.4b")
    assert transport.name == "ELM327 v1.4b serial adapter"


def test_first_request_allows_time_for_automatic_protocol_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = Elm327Transport("/dev/ttyUSB0")
    timeouts: list[float] = []

    def command(_: str, timeout_seconds: float) -> str:
        timeouts.append(timeout_seconds)
        return "41 0C 1A F8\r"

    monkeypatch.setattr(transport, "_command", command)

    transport.request(bytes.fromhex("010C"))
    transport.request(bytes.fromhex("010C"))

    assert timeouts == [transport.protocol_search_timeout_seconds, 2.0]


def test_timeout_interrupts_and_drains_adapter_before_next_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeSerial:
        def __init__(self) -> None:
            self.writes: list[bytes] = []
            self.response = bytearray()

        def reset_input_buffer(self) -> None:
            self.response.clear()

        def write(self, data: bytes) -> None:
            self.writes.append(data)
            if data == b"\x03":
                self.response.extend(b"STOPPED\r>")

        def flush(self) -> None:
            pass

        def read(self, size: int) -> bytes:
            data = bytes(self.response[:size])
            del self.response[:size]
            return data

    clock = iter((0.0, 1.0, 1.0, 1.0))
    monkeypatch.setattr(elm327_module, "monotonic", lambda: next(clock))
    transport = Elm327Transport("/dev/ttyUSB0")
    fake = FakeSerial()
    transport._serial = fake

    with pytest.raises(TransportError, match="timed out while processing 0100"):
        transport._command("0100", timeout_seconds=0.5)

    assert fake.writes == [b"0100\r", b"\x03"]


def test_connect_preserves_response_line_delimiters(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSerial:
        instance: "FakeSerial"

        def __init__(self, *_: object, **__: object) -> None:
            self.commands: list[str] = []
            self.response = bytearray()
            FakeSerial.instance = self

        def reset_input_buffer(self) -> None:
            self.response.clear()

        def write(self, data: bytes) -> None:
            self.commands.append(data.decode("ascii").strip())
            self.response.extend(b"OK\r>")

        def flush(self) -> None:
            pass

        def read(self, _: int) -> bytes:
            data = bytes(self.response)
            self.response.clear()
            return data

        def close(self) -> None:
            pass

    monkeypatch.setattr(serial, "Serial", FakeSerial)
    transport = Elm327Transport("/dev/ttyUSB0")
    transport.connect()
    transport.close()

    assert FakeSerial.instance.commands == ["ATZ", "ATE0", "ATL1", "ATS0", "ATH0", "ATSP0"]


def test_connect_rejects_unsupported_configuration_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RejectingSerial:
        def __init__(self, *_: object, **__: object) -> None:
            self.response = bytearray()

        def reset_input_buffer(self) -> None:
            self.response.clear()

        def write(self, data: bytes) -> None:
            command = data.decode("ascii").strip()
            self.response.extend(b"?\r>" if command == "ATL1" else b"OK\r>")

        def flush(self) -> None:
            pass

        def read(self, _: int) -> bytes:
            result = bytes(self.response)
            self.response.clear()
            return result

        def close(self) -> None:
            pass

    monkeypatch.setattr(serial, "Serial", RejectingSerial)
    with pytest.raises(TransportError, match="rejected ATL1"):
        Elm327Transport("/dev/ttyUSB0").connect()
