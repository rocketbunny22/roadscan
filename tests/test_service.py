from roadscan.adapters import AdapterCandidate
from roadscan.demo import demo_transport
from roadscan.errors import SafetyError, ScanCancelledError
from roadscan.safety import ReadOnlyPolicy
from roadscan.service import DiagnosticService
from roadscan.transports.replay import ReplayTransport


def test_demo_scan_returns_vehicle_data() -> None:
    transport = demo_transport()
    with transport:
        result = DiagnosticService(transport).scan()
    assert result.vin == "1HGCM82633A004352"
    assert any(value.key == "rpm" for value in result.live_values)
    assert result.trouble_codes[0].code == "P0133"


def test_safety_policy_blocks_mutating_service() -> None:
    try:
        ReadOnlyPolicy().validate(bytes.fromhex("04"))
    except SafetyError:
        return
    raise AssertionError("Mode 04 must remain blocked")


def test_adapter_candidate_has_device_and_label() -> None:
    adapter = AdapterCandidate("/dev/ttyUSB0", "/dev/ttyUSB0 — ELM327")
    assert adapter.device == "/dev/ttyUSB0"
    assert "ELM327" in adapter.label


def test_scan_reads_later_pid_ranges() -> None:
    transport = ReplayTransport(
        {
            b"\x01\x00": [bytes.fromhex("410000000001")],
            b"\x01\x20": [bytes.fromhex("412000000001")],
            b"\x01\x40": [bytes.fromhex("414040000000")],
            b"\x01\x42": [bytes.fromhex("41423150")],
            b"\x03": [bytes.fromhex("43")],
            b"\x07": [bytes.fromhex("47")],
            b"\x0a": [bytes.fromhex("4A")],
            b"\x09\x02": [bytes.fromhex("490201314847434D383236333341303034333532")],
        }
    )
    with transport:
        result = DiagnosticService(transport).scan()
    assert result.supported_pids == {0x20, 0x40, 0x42}
    assert [(value.key, value.value) for value in result.live_values] == [
        ("module_voltage", 12.624)
    ]


def test_scan_can_be_cancelled_before_transport_io() -> None:
    transport = demo_transport()
    with transport:
        try:
            DiagnosticService(transport).scan(cancelled=lambda: True)
        except ScanCancelledError:
            pass
        else:
            raise AssertionError("A cancelled scan must stop before issuing requests")


def test_scan_cancellation_during_discovery_propagates() -> None:
    transport = demo_transport()
    decisions = iter((False, False, True))
    with transport:
        try:
            DiagnosticService(transport).scan(cancelled=lambda: next(decisions))
        except ScanCancelledError:
            pass
        else:
            raise AssertionError("Cancellation during discovery must not become a warning")
