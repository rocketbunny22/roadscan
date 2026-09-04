from __future__ import annotations

from roadscan.dtc_catalog import describe_dtc
from roadscan.errors import ProtocolError
from roadscan.models import DiagnosticTroubleCode, LiveValue, ReadinessStatus

PID_LABELS = {
    0x03: ("fuel_system_status", "Fuel-system status", None),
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
    0x13: ("oxygen_sensors", "Oxygen sensors present", None),
    0x1C: ("obd_standard", "Supported OBD standard", None),
    0x1F: ("engine_run_time", "Engine run time", "s"),
    0x21: ("distance_with_mil", "Distance with MIL on", "km"),
    0x2E: ("evaporative_purge", "Commanded evaporative purge", "%"),
    0x2F: ("fuel_level", "Fuel level", "%"),
    0x30: ("warmups_since_clear", "Warm-ups since codes cleared", None),
    0x31: ("distance_since_clear", "Distance since diagnostic information cleared", "km"),
    0x33: ("barometric_pressure", "Barometric pressure", "kPa"),
    0x3C: ("catalyst_temp_b1s1", "Catalyst temperature bank 1 sensor 1", "°C"),
    0x3E: ("catalyst_temp_b1s2", "Catalyst temperature bank 1 sensor 2", "°C"),
    0x42: ("module_voltage", "Control-module voltage", "V"),
    0x43: ("absolute_load", "Absolute load", "%"),
    0x44: ("commanded_equivalence_ratio", "Commanded equivalence ratio", "λ"),
    0x45: ("relative_throttle", "Relative throttle position", "%"),
    0x47: ("absolute_throttle_b", "Absolute throttle position B", "%"),
    0x49: ("accelerator_pedal_d", "Accelerator pedal position D", "%"),
    0x4A: ("accelerator_pedal_e", "Accelerator pedal position E", "%"),
    0x4C: ("commanded_throttle", "Commanded throttle actuator", "%"),
    0x4D: ("time_with_mil", "Time with MIL on", "min"),
    0x4E: ("time_since_clear", "Time since codes cleared", "min"),
    0x51: ("fuel_type", "Fuel type", None),
    0x53: ("absolute_evap_pressure", "Absolute evaporative-system pressure", "kPa"),
}

OBD_STANDARDS = {
    1: "OBD-II (CARB)",
    2: "OBD (EPA)",
    3: "OBD and OBD-II",
    4: "OBD-I",
    5: "Not OBD compliant",
    6: "EOBD",
    7: "EOBD and OBD-II",
    8: "EOBD and OBD",
    9: "EOBD, OBD, and OBD-II",
    10: "JOBD",
    11: "JOBD and OBD-II",
    12: "JOBD and EOBD",
    13: "JOBD, EOBD, and OBD-II",
    21: "World Wide Harmonized OBD",
}

FUEL_TYPES = {
    0: "Not available",
    1: "Gasoline",
    2: "Methanol",
    3: "Ethanol",
    4: "Diesel",
    5: "LPG",
    6: "CNG",
    7: "Propane",
    8: "Electric",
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


def positive_responses(responses: list[bytes], service: int) -> list[bytes]:
    """Return every positive ECU response, preserving responder order."""
    expected = service + 0x40
    positive = [response for response in responses if response and response[0] == expected]
    if not positive:
        require_response(responses, service)
    return positive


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
        0x03: 2,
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
        0x13: 1,
        0x1C: 1,
        0x1F: 2,
        0x21: 2,
        0x2E: 1,
        0x2F: 1,
        0x30: 1,
        0x31: 2,
        0x33: 1,
        0x3C: 2,
        0x3E: 2,
        0x42: 2,
        0x43: 2,
        0x44: 2,
        0x45: 1,
        0x47: 1,
        0x49: 1,
        0x4A: 1,
        0x4C: 1,
        0x4D: 2,
        0x4E: 2,
        0x51: 1,
        0x53: 2,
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
    if pid in (0x04, 0x11, 0x2E, 0x2F, 0x45, 0x47, 0x49, 0x4A, 0x4C):
        value = round(data[0] * 100 / 255, 1)
    elif pid in (0x06, 0x07):
        value = round(data[0] * 100 / 128 - 100, 1)
    elif pid in (0x05, 0x0F):
        value = data[0] - 40
    elif pid in (0x0B, 0x0D, 0x30):
        value = data[0]
    elif pid == 0x0E:
        value = data[0] / 2 - 64
    elif pid == 0x0C:
        value = ((data[0] << 8) + data[1]) / 4
    elif pid == 0x10:
        value = ((data[0] << 8) + data[1]) / 100
    elif pid == 0x42:
        value = ((data[0] << 8) + data[1]) / 1000
    elif pid in (0x1F, 0x21, 0x31, 0x4D, 0x4E):
        value = (data[0] << 8) + data[1]
    elif pid == 0x33:
        value = data[0]
    elif pid in (0x3C, 0x3E):
        value = ((data[0] << 8) + data[1]) / 10 - 40
    elif pid == 0x43:
        value = round(((data[0] << 8) + data[1]) * 100 / 255, 1)
    elif pid == 0x44:
        value = round(((data[0] << 8) + data[1]) * 2 / 65536, 3)
    elif pid == 0x53:
        value = ((data[0] << 8) + data[1]) / 200
    elif pid == 0x03:
        states = {
            0x01: "open loop (temperature)",
            0x02: "closed loop",
            0x04: "open loop (load/deceleration)",
            0x08: "open loop (fault)",
            0x10: "closed loop (fault)",
        }
        active = [
            f"bank {bank}: {states.get(code, f'unknown 0x{code:02X}')}"
            for bank, code in enumerate(data[:2], start=1)
            if code
        ]
        value = "; ".join(active) or "Not reported"
    elif pid == 0x13:
        value = (
            ", ".join(f"B{bit // 4 + 1}S{bit % 4 + 1}" for bit in range(8) if data[0] & (1 << bit))
            or "None"
        )
    elif pid == 0x1C:
        value = OBD_STANDARDS.get(data[0], f"Standard code 0x{data[0]:02X}")
    elif pid == 0x51:
        value = FUEL_TYPES.get(data[0], f"Fuel type code 0x{data[0]:02X}")
    key, label, unit = PID_LABELS[pid]
    return LiveValue(key, label, value, unit)


def decode_readiness_status(response: bytes) -> ReadinessStatus:
    """Decode Mode 01 PID 01 without treating monitor support as completion."""
    if len(response) < 6 or response[:2] != b"\x41\x01":
        raise ProtocolError("Invalid Mode 01 monitor-status response")
    a, b, c, d = response[2:6]
    ignition_type = "compression" if b & 0x08 else "spark"
    common = (
        ("Misfire", 0x01),
        ("Fuel system", 0x02),
        ("Components", 0x04),
    )
    spark_primary = (
        ("Catalyst", 0x10),
        ("Heated catalyst", 0x20),
        ("Evaporative system", 0x40),
        ("Secondary air system", 0x80),
    )
    spark_secondary = (
        ("A/C refrigerant", 0x01),
        ("Oxygen sensor", 0x02),
        ("Oxygen-sensor heater", 0x04),
        ("EGR/VVT", 0x08),
    )
    compression_primary = (
        ("NMHC catalyst", 0x10),
        ("NOx/SCR", 0x20),
        ("Boost pressure", 0x80),
    )
    compression_secondary = (
        ("Exhaust-gas sensor", 0x01),
        ("PM filter", 0x02),
        ("EGR/VVT", 0x04),
    )
    incomplete = [name for name, bit in common if b & bit and c & bit]
    primary = compression_primary if ignition_type == "compression" else spark_primary
    secondary = compression_secondary if ignition_type == "compression" else spark_secondary
    incomplete.extend(name for name, bit in primary if b & bit and c & bit)
    incomplete.extend(name for name, bit in secondary if d & bit and d & (bit << 4))
    return ReadinessStatus(
        mil_on=bool(a & 0x80),
        stored_dtc_count=a & 0x7F,
        ignition_type=ignition_type,
        incomplete_monitors=tuple(incomplete),
    )


def decode_dtcs(response: bytes, status: str) -> list[DiagnosticTroubleCode]:
    if not response or response[0] not in (0x43, 0x47, 0x4A):
        raise ProtocolError("Invalid diagnostic trouble code response")
    data = response[1:]
    if len(data) % 2:
        if data[-1] != 0:
            raise ProtocolError("Diagnostic trouble code response has an incomplete code")
        data = data[:-1]
    result = []
    for index in range(0, len(data), 2):
        first, second = data[index], data[index + 1]
        if first == 0 and second == 0:
            continue
        prefix = "PCBU"[(first >> 6) & 0b11]
        code = f"{prefix}{(first >> 4) & 0b11:X}{first & 0x0F:X}{second:02X}"
        result.append(DiagnosticTroubleCode(code, status, describe_dtc(code)))
    return result


def decode_vin(response: bytes) -> str:
    if len(response) < 3 or response[:2] != b"\x49\x02":
        raise ProtocolError("Invalid Mode 09 VIN response")
    vin = response[3:].decode("ascii", errors="ignore").strip(" \x00")
    if len(vin) != 17 or any(character in "IOQ" or not character.isalnum() for character in vin):
        raise ProtocolError("Vehicle returned an invalid VIN")
    return vin


def decode_vin_responses(responses: list[bytes]) -> str:
    """Decode either one reassembled VIN reply or numbered response fragments."""
    candidates = [response for response in responses if response[:2] == b"\x49\x02"]
    complete_error: ProtocolError | None = None
    for response in candidates:
        if len(response) >= 20:
            try:
                return decode_vin(response)
            except ProtocolError as error:
                complete_error = error
    fragments = sorted(
        (response for response in candidates if len(response) < 20),
        key=lambda response: response[2] if len(response) > 2 else 0,
    )
    if not fragments and complete_error is not None:
        raise complete_error
    if not fragments or any(len(response) < 4 for response in fragments):
        raise ProtocolError("Vehicle did not return a VIN")
    sequence = [response[2] for response in fragments]
    if sequence != list(range(1, len(fragments) + 1)):
        raise ProtocolError("Vehicle returned incomplete VIN fragments")
    return decode_vin(b"\x49\x02\x01" + b"".join(response[3:] for response in fragments))
