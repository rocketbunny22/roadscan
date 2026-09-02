import pytest
import serial

from roadscan.errors import TransportError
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


@pytest.mark.parametrize("raw", ["STOPPED\r", "41 0C 1AF\r", "GARBAGE\r"])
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
