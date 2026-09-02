from __future__ import annotations

from roadscan.errors import ProtocolError
from roadscan.dtc_catalog import describe_dtc
from roadscan.models import DiagnosticTroubleCode, LiveValue


PID_LABELS = {
    0x04: ("engine_load", "Calculated engine load", "%"),
    0x05: ("coolant_temp", "Coolant temperature", "°C"),
    0x0B: ("intake_pressure", "Intake manifold pressure", "kPa"),
    0x0C: ("rpm", "Engine RPM", "rpm"),
    0x0D: ("speed", "Vehicle speed", "km/h"),
    0x0F: ("intake_temp", "Intake-air temperature", "°C"),
    0x10: ("maf", "Mass air flow", "g/s"),
    0x11: ("throttle", "Throttle position", "%"),
    0x2F: ("fuel_level", "Fuel level", "%"),
    0x42: ("module_voltage", "Control-module voltage", "V"),
}


def require_response(responses: list[bytes], service: int) -> bytes:
    expected = service + 0x40
    for response in responses:
        if response and response[0] == expected:
            return response
    raise ProtocolError(f"No positive response for OBD service 0x{service:02X}")


def decode_supported_pids(response: bytes) -> set[int]:
    if len(response) < 6 or response[:2] != b"\x41\x00":
        raise ProtocolError("Invalid Mode 01 supported-PID response")
    bitmap = int.from_bytes(response[2:6], "big")
    return {pid for pid in range(1, 33) if bitmap & (1 << (32 - pid))}


def decode_live_value(pid: int, response: bytes) -> LiveValue:
    if len(response) < 3 or response[0] != 0x41 or response[1] != pid:
        raise ProtocolError(f"Invalid Mode 01 response for PID 0x{pid:02X}")
    data = response[2:]
    if pid in (0x04, 0x11, 0x2F):
        value = round(data[0] * 100 / 255, 1)
    elif pid in (0x05, 0x0F):
        value = data[0] - 40
    elif pid == 0x0B or pid == 0x0D:
        value = data[0]
    elif pid == 0x0C:
        value = ((data[0] << 8) + data[1]) / 4
    elif pid == 0x10:
        value = ((data[0] << 8) + data[1]) / 100
    elif pid == 0x42:
        value = ((data[0] << 8) + data[1]) / 1000
    else:
        raise ProtocolError(f"No decoder is registered for PID 0x{pid:02X}")
    key, label, unit = PID_LABELS[pid]
    return LiveValue(key, label, value, unit)


def decode_dtcs(response: bytes, status: str) -> list[DiagnosticTroubleCode]:
    if not response or response[0] not in (0x43, 0x47, 0x4A):
        raise ProtocolError("Invalid diagnostic trouble code response")
    result = []
    for index in range(1, len(response) - 1, 2):
        first, second = response[index], response[index + 1]
        if first == 0 and second == 0:
            continue
        prefix = "PCBU"[(first >> 6) & 0b11]
        code = f"{prefix}{(first >> 4) & 0b11:X}{first & 0x0F:X}{second:02X}"
        result.append(DiagnosticTroubleCode(code, status, describe_dtc(code)))
    return result


def decode_vin(response: bytes) -> str:
    if len(response) < 3 or response[:2] != b"\x49\x02":
        raise ProtocolError("Invalid Mode 09 VIN response")
    vin = response[3:].decode("ascii", errors="ignore").strip()
    if not vin:
        raise ProtocolError("Vehicle did not return a VIN")
    return vin
