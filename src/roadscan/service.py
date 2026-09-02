from __future__ import annotations

from roadscan.errors import ProtocolError, RoadScanError
from roadscan.models import ScanResult
from roadscan.protocol import PID_LABELS, decode_dtcs, decode_live_value, decode_supported_pids, decode_vin, require_response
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
            response = require_response(self.request(b"\x01\x00"), 0x01)
            result.supported_pids = decode_supported_pids(response)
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
                    result.trouble_codes.extend(decode_dtcs(require_response(responses, service), status))
            except RoadScanError as error:
                result.warnings.append(f"Could not read {status} DTCs: {error}")

        try:
            result.vin = decode_vin(require_response(self.request(b"\x09\x02"), 0x09))
        except RoadScanError as error:
            result.warnings.append(f"Could not read VIN: {error}")
        return result

