from types import SimpleNamespace

from roadscan import adapters


def test_discovery_only_returns_devices_that_identify_as_obd_adapters(monkeypatch) -> None:
    ports = [
        SimpleNamespace(device="/dev/ttyUSB0"),
        SimpleNamespace(device="/dev/ttyUSB1"),
        SimpleNamespace(device="/dev/ttyACM0"),
    ]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: ports)
    identities = {
        "/dev/ttyUSB0": "ELM327 v1.5",
        "/dev/ttyUSB1": None,
        "/dev/ttyACM0": None,
    }
    monkeypatch.setattr(adapters, "identify_serial_adapter", identities.get)

    assert adapters.discover_serial_adapters() == [
        adapters.AdapterCandidate("/dev/ttyUSB0", "/dev/ttyUSB0 — ELM327 v1.5")
    ]


def test_identification_accepts_supported_adapter_response(monkeypatch) -> None:
    class FakeSerial:
        def __init__(self, *args, **kwargs) -> None:
            self.response = bytearray(b"ATI\r\rELM327 v2.3\r>")
            self.closed = False

        def reset_input_buffer(self) -> None:
            pass

        def write(self, data: bytes) -> None:
            assert data == b"ATI\r"

        def flush(self) -> None:
            pass

        def read(self, size: int) -> bytes:
            data = bytes(self.response[:size])
            del self.response[:size]
            return data

        def close(self) -> None:
            self.closed = True

    fake = FakeSerial()
    monkeypatch.setattr("serial.Serial", lambda *args, **kwargs: fake)

    assert adapters.identify_serial_adapter("/dev/ttyUSB0") == "ELM327 v2.3"
    assert fake.closed


def test_identification_rejects_unrelated_serial_device(monkeypatch) -> None:
    class FakeSerial:
        def __init__(self, *args, **kwargs) -> None:
            self.response = bytearray(b"Linux console\r>")

        def reset_input_buffer(self) -> None:
            pass

        def write(self, data: bytes) -> None:
            pass

        def flush(self) -> None:
            pass

        def read(self, size: int) -> bytes:
            data = bytes(self.response[:size])
            del self.response[:size]
            return data

        def close(self) -> None:
            pass

    monkeypatch.setattr("serial.Serial", FakeSerial)

    assert adapters.identify_serial_adapter("/dev/ttyACM0") is None
