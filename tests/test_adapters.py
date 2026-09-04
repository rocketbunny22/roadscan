from types import SimpleNamespace

from roadscan import adapters


def test_discovery_only_returns_devices_that_identify_as_obd_adapters(monkeypatch) -> None:
    ports = [
        SimpleNamespace(
            device="/dev/ttyUSB0",
            vid=0x0403,
            description="OBDLink EX",
            manufacturer="ScanTool.net LLC",
            product="OBDLink EX",
            hwid="USB VID:PID=0403:6015",
        ),
        SimpleNamespace(
            device="/dev/ttyUSB1",
            vid=0x1234,
            description="USB serial device",
            manufacturer=None,
            product=None,
            hwid="USB VID:PID=1234:5678",
        ),
        SimpleNamespace(
            device="/dev/ttyS0",
            vid=None,
            description="n/a",
            manufacturer=None,
            product=None,
            hwid="PNP0501",
        ),
    ]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: ports)
    probes: list[tuple[str, int]] = []

    def identify(device: str, baudrate: int) -> str | None:
        probes.append((device, baudrate))
        return "ELM327 v1.5" if (device, baudrate) == ("/dev/ttyUSB0", 115200) else None

    monkeypatch.setattr(adapters, "identify_serial_adapter", identify)

    assert adapters.discover_serial_adapters() == [
        adapters.AdapterCandidate(
            "/dev/ttyUSB0", "/dev/ttyUSB0 — ELM327 v1.5", 115200, "ELM327 v1.5"
        )
    ]
    assert not any(device == "/dev/ttyS0" for device, _ in probes)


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
