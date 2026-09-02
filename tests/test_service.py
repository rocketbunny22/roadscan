from roadscan.demo import demo_transport
from roadscan.errors import SafetyError
from roadscan.safety import ReadOnlyPolicy
from roadscan.service import DiagnosticService
from roadscan.adapters import AdapterCandidate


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
