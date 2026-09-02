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
