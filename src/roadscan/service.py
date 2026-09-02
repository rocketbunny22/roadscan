from __future__ import annotations

from roadscan.errors import RoadScanError
from roadscan.models import ScanResult
from roadscan.protocol import (
    PID_LABELS,
    decode_dtcs,
    decode_live_value,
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

    def scan(self) -> ScanResult:
        result = ScanResult(adapter_name=self.transport.name)
        try:
            self._read_supported_pids(result)
        except RoadScanError as error:
            result.warnings.append(f"Could not determine supported PIDs: {error}")

        for pid in PID_LABELS:
            if result.supported_pids and pid not in result.supported_pids:
                continue
            try:
                response = require_response(self.request(bytes((0x01, pid))), 0x01)
                result.live_values.append(decode_live_value(pid, response))
            except RoadScanError as error:
                result.warnings.append(f"PID 0x{pid:02X}: {error}")

        for service, status in ((0x03, "stored"), (0x07, "pending"), (0x0A, "permanent")):
            try:
                responses = self.request(bytes((service,)))
                if responses:
                    result.trouble_codes.extend(
                        decode_dtcs(require_response(responses, service), status)
                    )
            except RoadScanError as error:
                result.warnings.append(f"Could not read {status} DTCs: {error}")

        try:
            result.vin = decode_vin(require_response(self.request(b"\x09\x02"), 0x09))
        except RoadScanError as error:
            result.warnings.append(f"Could not read VIN: {error}")
        return result

    def _read_supported_pids(self, result: ScanResult) -> None:
        """Follow the supported-PID bitmap chain advertised by the vehicle."""
        base_pid = 0x00
        while True:
            response = require_response(self.request(bytes((0x01, base_pid))), 0x01)
            advertised = decode_supported_pids(response, base_pid)
            result.supported_pids.update(advertised)
            next_base = base_pid + 0x20
            if next_base not in advertised or next_base > 0xE0:
                return
            base_pid = next_base
