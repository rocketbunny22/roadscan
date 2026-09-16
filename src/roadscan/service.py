from __future__ import annotations

from collections.abc import Callable

from roadscan.errors import (
    ClearCodesOutcomeUnknown,
    ProtocolError,
    RoadScanError,
    SafetyError,
    ScanCancelledError,
)
from roadscan.models import ReadinessStatus, ScanResult
from roadscan.protocol import (
    PID_LABELS,
    decode_dtcs,
    decode_live_value,
    decode_readiness_status,
    decode_supported_pids,
    decode_vin_responses,
    positive_responses,
)
from roadscan.safety import ClearCodesPolicy, ReadOnlyPolicy
from roadscan.transports.base import ObdTransport


class DiagnosticService:
    clear_confirmation = "CLEAR"

    def __init__(self, transport: ObdTransport, policy: ReadOnlyPolicy | None = None) -> None:
        self.transport = transport
        self.policy = policy or ReadOnlyPolicy()

    def request(self, payload: bytes) -> list[bytes]:
        self.policy.validate(payload)
        return self.transport.request(payload)

    def clear_trouble_codes(
        self,
        pre_clear_result: ScanResult,
        *,
        confirmation: str,
        engine_off_confirmed: bool,
    ) -> int:
        """Clear emissions-related diagnostic information with fail-closed guards.

        This deliberately bypasses ``request`` so the normal read-only policy remains
        unchanged. The dedicated policy accepts only the single-byte Mode 04 command.
        """
        if confirmation != self.clear_confirmation:
            raise SafetyError(f"Type {self.clear_confirmation} to confirm code clearing")
        if not engine_off_confirmed:
            raise SafetyError("Confirm that the vehicle is parked with the engine off")
        if any(
            value.key in {"rpm", "speed"} and float(value.value) > 0
            for value in pre_clear_result.live_values
        ):
            raise SafetyError("Code clearing is blocked because the vehicle appears to be running")

        payload = ClearCodesPolicy.request
        ClearCodesPolicy().validate(payload)
        try:
            return len(positive_responses(self.transport.request(payload), 0x04))
        except RoadScanError as error:
            raise ClearCodesOutcomeUnknown(
                "A Mode 04 request was attempted but was not positively acknowledged; "
                "the outcome is unknown. Do not retry automatically. Run a diagnostic scan "
                "to inspect the vehicle state."
            ) from error

    def scan(
        self,
        on_progress: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> ScanResult:
        result = ScanResult(adapter_name=self.transport.name)
        self._check_cancelled(cancelled)
        self._progress(on_progress, "Discovering supported PIDs")
        try:
            self._read_supported_pids(result, cancelled)
        except ScanCancelledError:
            raise
        except RoadScanError as error:
            result.warnings.append(f"Could not determine supported PIDs: {error}")

        if not result.supported_pids or 0x01 in result.supported_pids:
            self._check_cancelled(cancelled)
            self._progress(on_progress, "Reading readiness monitors")
            try:
                responses = positive_responses(self.request(b"\x01\x01"), 0x01)
                statuses = [
                    decode_readiness_status(response)
                    for response in responses
                    if response[:2] == b"\x41\x01"
                ]
                if not statuses:
                    raise ProtocolError("No Mode 01 monitor-status response")
                result.readiness = self._merge_readiness(statuses)
            except ScanCancelledError:
                raise
            except RoadScanError as error:
                result.warnings.append(f"Could not read readiness monitors: {error}")

        for pid in PID_LABELS:
            self._check_cancelled(cancelled)
            self._progress(on_progress, f"Reading PID 0x{pid:02X}")
            if result.supported_pids and pid not in result.supported_pids:
                continue
            try:
                responses = positive_responses(self.request(bytes((0x01, pid))), 0x01)
                values = {
                    decode_live_value(pid, response)
                    for response in responses
                    if response[:2] == bytes((0x41, pid))
                }
                if not values:
                    raise ProtocolError(f"No Mode 01 response for PID 0x{pid:02X}")
                result.live_values.extend(sorted(values, key=lambda value: str(value.value)))
            except ScanCancelledError:
                raise
            except RoadScanError as error:
                result.warnings.append(f"PID 0x{pid:02X}: {error}")

        for service, status in ((0x03, "stored"), (0x07, "pending"), (0x0A, "permanent")):
            self._check_cancelled(cancelled)
            self._progress(on_progress, f"Reading {status} trouble codes")
            try:
                responses = self.request(bytes((service,)))
                for response in positive_responses(responses, service):
                    result.trouble_codes.extend(decode_dtcs(response, status))
            except ScanCancelledError:
                raise
            except RoadScanError as error:
                result.warnings.append(f"Could not read {status} DTCs: {error}")

        try:
            self._check_cancelled(cancelled)
            self._progress(on_progress, "Reading vehicle identification number")
            responses = positive_responses(self.request(b"\x09\x02"), 0x09)
            result.vin = decode_vin_responses(responses)
        except ScanCancelledError:
            raise
        except RoadScanError as error:
            result.warnings.append(f"Could not read VIN: {error}")
        return result

    @staticmethod
    def _progress(callback: Callable[[str], None] | None, message: str) -> None:
        if callback is not None:
            callback(message)

    @staticmethod
    def _merge_readiness(statuses: list[ReadinessStatus]) -> ReadinessStatus:
        ignition_types = {status.ignition_type for status in statuses}
        incomplete = tuple(
            dict.fromkeys(monitor for status in statuses for monitor in status.incomplete_monitors)
        )
        return ReadinessStatus(
            mil_on=any(status.mil_on for status in statuses),
            stored_dtc_count=max(status.stored_dtc_count for status in statuses),
            ignition_type=ignition_types.pop() if len(ignition_types) == 1 else "mixed",
            incomplete_monitors=incomplete,
        )

    @staticmethod
    def _check_cancelled(callback: Callable[[], bool] | None) -> None:
        if callback is not None and callback():
            raise ScanCancelledError("Scan cancelled")

    def _read_supported_pids(
        self, result: ScanResult, cancelled: Callable[[], bool] | None
    ) -> None:
        """Follow the supported-PID bitmap chain advertised by the vehicle."""
        base_pid = 0x00
        while True:
            self._check_cancelled(cancelled)
            responses = positive_responses(self.request(bytes((0x01, base_pid))), 0x01)
            matching = [
                response for response in responses if response[:2] == bytes((0x41, base_pid))
            ]
            if not matching:
                raise ProtocolError(f"No supported-PID response for range 0x{base_pid:02X}")
            advertised = set().union(
                *(decode_supported_pids(response, base_pid) for response in matching)
            )
            result.supported_pids.update(advertised)
            next_base = base_pid + 0x20
            if next_base not in advertised or next_base > 0xE0:
                return
            base_pid = next_base
