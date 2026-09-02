from __future__ import annotations

from roadscan.dtc_catalog import describe_dtc
from roadscan.errors import ProtocolError
from roadscan.models import DiagnosticTroubleCode, LiveValue, ReadinessStatus

PID_LABELS = {
    0x04: ("engine_load", "Calculated engine load", "%"),
    0x05: ("coolant_temp", "Coolant temperature", "°C"),
    0x06: ("short_term_fuel_trim", "Short-term fuel trim bank 1", "%"),
    0x07: ("long_term_fuel_trim", "Long-term fuel trim bank 1", "%"),
    0x0B: ("intake_pressure", "Intake manifold pressure", "kPa"),
    0x0C: ("rpm", "Engine RPM", "rpm"),
    0x0D: ("speed", "Vehicle speed", "km/h"),
    0x0E: ("timing_advance", "Timing advance", "°"),
    0x0F: ("intake_temp", "Intake-air temperature", "°C"),
    0x10: ("maf", "Mass air flow", "g/s"),
    0x11: ("throttle", "Throttle position", "%"),
    0x2F: ("fuel_level", "Fuel level", "%"),
    0x21: ("distance_with_mil", "Distance with MIL on", "km"),
    0x31: ("distance_since_clear", "Distance since diagnostic information cleared", "km"),
    0x33: ("barometric_pressure", "Barometric pressure", "kPa"),
    0x42: ("module_voltage", "Control-module voltage", "V"),
}


def require_response(responses: list[bytes], service: int) -> bytes:
    """Return a positive response or surface the ECU's negative response."""
    expected = service + 0x40
    for response in responses:
        if response and response[0] == expected:
            return response
    for response in responses:
        if len(response) >= 3 and response[:2] == bytes((0x7F, service)):
            raise ProtocolError(
                f"OBD service 0x{service:02X} was rejected with NRC 0x{response[2]:02X}"
            )
    raise ProtocolError(f"No positive response for OBD service 0x{service:02X}")


def decode_supported_pids(response: bytes, base_pid: int = 0x00) -> set[int]:
    """Decode one Mode 01 supported-PID bitmap.

    ``base_pid`` is one of 00, 20, 40, and so on.  Its bitmap advertises the
    following 32 PIDs, including the next bitmap PID when more ranges exist.
    """
    if not 0 <= base_pid <= 0xE0 or base_pid % 0x20:
        raise ValueError("Supported-PID base must be a 0x20-aligned byte")
    if len(response) != 6 or response[:2] != bytes((0x41, base_pid)):
        raise ProtocolError("Invalid Mode 01 supported-PID response")
    bitmap = int.from_bytes(response[2:6], "big")
    return {base_pid + offset for offset in range(1, 33) if bitmap & (1 << (32 - offset))}


def decode_live_value(pid: int, response: bytes) -> LiveValue:
    required_lengths = {
        0x04: 1,
        0x05: 1,
        0x06: 1,
        0x07: 1,
        0x0B: 1,
        0x0C: 2,
        0x0D: 1,
        0x0E: 1,
        0x0F: 1,
        0x10: 2,
        0x11: 1,
        0x2F: 1,
        0x21: 2,
        0x31: 2,
        0x33: 1,
        0x42: 2,
    }
    if pid not in PID_LABELS:
        raise ProtocolError(f"No decoder is registered for PID 0x{pid:02X}")
    if (
        len(response) < 2
        or response[0] != 0x41
        or response[1] != pid
        or len(response[2:]) < required_lengths[pid]
    ):
        raise ProtocolError(f"Invalid Mode 01 response for PID 0x{pid:02X}")
    data = response[2:]
    if pid in (0x04, 0x11, 0x2F):
        value = round(data[0] * 100 / 255, 1)
    elif pid in (0x06, 0x07):
        value = round(data[0] * 100 / 128 - 100, 1)
    elif pid in (0x05, 0x0F):
        value = data[0] - 40
    elif pid == 0x0B or pid == 0x0D:
        value = data[0]
    elif pid == 0x0E:
        value = data[0] / 2 - 64
    elif pid == 0x0C:
        value = ((data[0] << 8) + data[1]) / 4
    elif pid == 0x10:
        value = ((data[0] << 8) + data[1]) / 100
    elif pid == 0x42:
        value = ((data[0] << 8) + data[1]) / 1000
    elif pid in (0x21, 0x31):
        value = (data[0] << 8) + data[1]
    elif pid == 0x33:
        value = data[0]
    key, label, unit = PID_LABELS[pid]
    return LiveValue(key, label, value, unit)


def decode_readiness_status(response: bytes) -> ReadinessStatus:
    """Decode Mode 01 PID 01 without treating monitor support as completion."""
    if len(response) < 6 or response[:2] != b"\x41\x01":
        raise ProtocolError("Invalid Mode 01 monitor-status response")
    a, b, c, d = response[2:6]
    ignition_type = "compression" if b & 0x08 else "spark"
    # C advertises monitor support and D reports the corresponding incomplete tests.
    monitors = (
        ("Misfire", 0x80),
        ("Fuel system", 0x40),
        ("Components", 0x20),
        ("Catalyst", 0x10),
        ("Heated catalyst", 0x08),
        ("Evaporative system", 0x04),
        ("Secondary air system", 0x02),
        ("A/C refrigerant", 0x01),
    )
    incomplete = [name for name, bit in monitors if c & bit and d & bit]
    return ReadinessStatus(
        mil_on=bool(a & 0x80),
        stored_dtc_count=a & 0x7F,
        ignition_type=ignition_type,
        incomplete_monitors=tuple(incomplete),
    )


def decode_dtcs(response: bytes, status: str) -> list[DiagnosticTroubleCode]:
    if not response or response[0] not in (0x43, 0x47, 0x4A):
        raise ProtocolError("Invalid diagnostic trouble code response")
    if (len(response) - 1) % 2:
        raise ProtocolError("Diagnostic trouble code response has an incomplete code")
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
