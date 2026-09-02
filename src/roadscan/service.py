from __future__ import annotations

from collections.abc import Callable

from roadscan.errors import RoadScanError, ScanCancelledError
from roadscan.models import ScanResult
from roadscan.protocol import (
    PID_LABELS,
    decode_dtcs,
    decode_live_value,
    decode_readiness_status,
    decode_supported_pids,
    decode_vin,
    require_response,
)
from roadscan.safety import ReadOnlyPolicy
from roadscan.transports.base import ObdTransport


class DiagnosticService:
    def __init__(self, transport: ObdTransport, policy: ReadOnlyPolicy | None = None) -> None:
        self.transport = transport
        self.policy = policy or ReadOnlyPolicy()

    def request(self, payload: bytes) -> list[bytes]:
        self.policy.validate(payload)
        return self.transport.request(payload)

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
                response = require_response(self.request(b"\x01\x01"), 0x01)
                result.readiness = decode_readiness_status(response)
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
                response = require_response(self.request(bytes((0x01, pid))), 0x01)
                result.live_values.append(decode_live_value(pid, response))
            except ScanCancelledError:
                raise
            except RoadScanError as error:
                result.warnings.append(f"PID 0x{pid:02X}: {error}")

        for service, status in ((0x03, "stored"), (0x07, "pending"), (0x0A, "permanent")):
            self._check_cancelled(cancelled)
            self._progress(on_progress, f"Reading {status} trouble codes")
            try:
                responses = self.request(bytes((service,)))
                if responses:
                    result.trouble_codes.extend(
                        decode_dtcs(require_response(responses, service), status)
                    )
            except ScanCancelledError:
                raise
            except RoadScanError as error:
                result.warnings.append(f"Could not read {status} DTCs: {error}")

        try:
            self._check_cancelled(cancelled)
            self._progress(on_progress, "Reading vehicle identification number")
            result.vin = decode_vin(require_response(self.request(b"\x09\x02"), 0x09))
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
            response = require_response(self.request(bytes((0x01, base_pid))), 0x01)
            advertised = decode_supported_pids(response, base_pid)
            result.supported_pids.update(advertised)
            next_base = base_pid + 0x20
            if next_base not in advertised or next_base > 0xE0:
                return
            base_pid = next_base
