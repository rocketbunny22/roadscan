from roadscan.adapters import AdapterCandidate
from roadscan.demo import demo_transport
from roadscan.errors import ClearCodesOutcomeUnknown, SafetyError, ScanCancelledError
from roadscan.models import LiveValue, ScanResult
from roadscan.safety import ClearCodesPolicy, ReadOnlyPolicy
from roadscan.service import DiagnosticService
from roadscan.transports.replay import ReplayTransport


def test_demo_scan_returns_vehicle_data() -> None:
    transport = demo_transport()
    with transport:
        result = DiagnosticService(transport).scan()
    assert result.vin == "1HGCM82633A004352"
    assert any(value.key == "rpm" for value in result.live_values)
    assert result.trouble_codes[0].code == "P0133"
    assert result.warnings == []


def test_safety_policy_blocks_mutating_service() -> None:
    try:
        ReadOnlyPolicy().validate(bytes.fromhex("04"))
    except SafetyError:
        return
    raise AssertionError("Mode 04 must remain blocked")


def test_clear_codes_uses_dedicated_policy_and_sends_once() -> None:
    class RecordingTransport(ReplayTransport):
        def __init__(self) -> None:
            super().__init__({b"\x04": [b"\x44"]})
            self.requests: list[bytes] = []

        def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
            self.requests.append(payload)
            return super().request(payload, timeout_seconds)

    transport = RecordingTransport()
    with transport:
        acknowledgements = DiagnosticService(transport).clear_trouble_codes(
            ScanResult(live_values=[LiveValue("rpm", "Engine RPM", 0, "rpm")]),
            confirmation="CLEAR",
            engine_off_confirmed=True,
        )
    assert acknowledgements == 1
    assert transport.requests == [b"\x04"]


def test_clear_codes_fails_closed_before_transport_io() -> None:
    transport = ReplayTransport({b"\x04": [b"\x44"]})
    service = DiagnosticService(transport)
    cases = (
        (ScanResult(), "clear", True),
        (ScanResult(), "CLEAR", False),
        (
            ScanResult(live_values=[LiveValue("rpm", "Engine RPM", 750, "rpm")]),
            "CLEAR",
            True,
        ),
        (
            ScanResult(live_values=[LiveValue("speed", "Vehicle speed", 1, "km/h")]),
            "CLEAR",
            True,
        ),
    )
    for snapshot, confirmation, engine_off in cases:
        try:
            service.clear_trouble_codes(
                snapshot,
                confirmation=confirmation,
                engine_off_confirmed=engine_off,
            )
        except SafetyError:
            pass
        else:
            raise AssertionError("An unsafe clear request must be rejected")


def test_clear_codes_policy_rejects_every_other_payload() -> None:
    ClearCodesPolicy().validate(b"\x04")
    for payload in (b"", b"\x04\x00", b"\x01\x04", b"\x14"):
        try:
            ClearCodesPolicy().validate(payload)
        except SafetyError:
            pass
        else:
            raise AssertionError(f"Unexpected clear payload accepted: {payload.hex()}")


def test_unacknowledged_clear_reports_unknown_outcome_without_retry() -> None:
    class RecordingTransport(ReplayTransport):
        def __init__(self) -> None:
            super().__init__({b"\x04": [bytes.fromhex("7F0411")]})
            self.requests = 0

        def request(self, payload: bytes, timeout_seconds: float = 2.0) -> list[bytes]:
            self.requests += 1
            return super().request(payload, timeout_seconds)

    transport = RecordingTransport()
    with transport:
        try:
            DiagnosticService(transport).clear_trouble_codes(
                ScanResult(),
                confirmation="CLEAR",
                engine_off_confirmed=True,
            )
        except ClearCodesOutcomeUnknown as error:
            assert "outcome is unknown" in str(error)
        else:
            raise AssertionError("A rejected clear request must not be reported as successful")
    assert transport.requests == 1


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


def test_scan_collects_dtcs_from_multiple_ecus() -> None:
    transport = demo_transport()
    transport._responses[b"\x03"] = [bytes.fromhex("430133"), bytes.fromhex("430300")]
    with transport:
        result = DiagnosticService(transport).scan()
    assert [dtc.code for dtc in result.trouble_codes] == ["P0133", "P0300"]


def test_supported_pids_are_unioned_across_ecus() -> None:
    transport = ReplayTransport(
        {b"\x01\x00": [bytes.fromhex("410080000000"), bytes.fromhex("410040000000")]}
    )
    result = ScanResult()
    with transport:
        DiagnosticService(transport)._read_supported_pids(result, None)
    assert result.supported_pids == {1, 2}


def test_distinct_live_values_from_multiple_ecus_are_preserved() -> None:
    transport = demo_transport()
    transport._responses[b"\x01\x0c"] = [
        bytes.fromhex("410C1AF8"),
        bytes.fromhex("410C1B00"),
    ]
    with transport:
        result = DiagnosticService(transport).scan()
    assert [value.value for value in result.live_values if value.key == "rpm"] == [1726.0, 1728.0]
