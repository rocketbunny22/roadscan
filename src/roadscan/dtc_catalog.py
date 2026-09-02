"""Human-readable generic OBD-II DTC descriptions.

This is deliberately a small, curated catalog rather than a claim of complete
manufacturer coverage. Manufacturer-specific P1xxx/P3xxx, B, C, and U codes may
use different meanings across makes; callers receive a clear fallback for those.
Add confirmed descriptions here as vehicle support grows.
"""

DTC_DESCRIPTIONS: dict[str, str] = {
    "P0100": "Mass or volume air flow circuit malfunction",
    "P0101": "Mass or volume air flow circuit range/performance problem",
    "P0102": "Mass or volume air flow circuit low input",
    "P0103": "Mass or volume air flow circuit high input",
    "P0115": "Engine coolant temperature circuit malfunction",
    "P0116": "Engine coolant temperature circuit range/performance problem",
    "P0117": "Engine coolant temperature circuit low input",
    "P0118": "Engine coolant temperature circuit high input",
    "P0120": "Throttle/pedal position sensor or switch A circuit malfunction",
    "P0121": "Throttle/pedal position sensor or switch A circuit range/performance problem",
    "P0128": "Coolant temperature below thermostat regulating temperature",
    "P0130": "Oxygen sensor circuit malfunction (Bank 1, Sensor 1)",
    "P0131": "Oxygen sensor circuit low voltage (Bank 1, Sensor 1)",
    "P0132": "Oxygen sensor circuit high voltage (Bank 1, Sensor 1)",
    "P0133": "Oxygen sensor circuit slow response (Bank 1, Sensor 1)",
    "P0134": "Oxygen sensor circuit no activity detected (Bank 1, Sensor 1)",
    "P0140": "Oxygen sensor circuit no activity detected (Bank 1, Sensor 2)",
    "P0171": "System too lean (Bank 1)",
    "P0172": "System too rich (Bank 1)",
    "P0174": "System too lean (Bank 2)",
    "P0175": "System too rich (Bank 2)",
    "P0200": "Injector circuit malfunction",
    "P0217": "Engine coolant over-temperature condition",
    "P0300": "Random/multiple cylinder misfire detected",
    "P0301": "Cylinder 1 misfire detected",
    "P0302": "Cylinder 2 misfire detected",
    "P0303": "Cylinder 3 misfire detected",
    "P0304": "Cylinder 4 misfire detected",
    "P0325": "Knock sensor 1 circuit malfunction (Bank 1 or single sensor)",
    "P0335": "Crankshaft position sensor A circuit malfunction",
    "P0340": "Camshaft position sensor A circuit malfunction (Bank 1 or single sensor)",
    "P0401": "Exhaust gas recirculation flow insufficient detected",
    "P0402": "Exhaust gas recirculation flow excessive detected",
    "P0420": "Catalyst system efficiency below threshold (Bank 1)",
    "P0430": "Catalyst system efficiency below threshold (Bank 2)",
    "P0440": "Evaporative emission system malfunction",
    "P0441": "Evaporative emission system incorrect purge flow",
    "P0442": "Evaporative emission system leak detected (small leak)",
    "P0455": "Evaporative emission system leak detected (gross leak)",
    "P0500": "Vehicle speed sensor malfunction",
    "P0507": "Idle control system RPM higher than expected",
    "P0562": "System voltage low",
    "P0600": "Serial communication link malfunction",
    "P0700": "Transmission control system malfunction request",
}


def describe_dtc(code: str) -> str:
    """Return a description without overstating coverage of proprietary codes."""
    if description := DTC_DESCRIPTIONS.get(code):
        return description
    system = {
        "P": "powertrain",
        "B": "body",
        "C": "chassis",
        "U": "network/communication",
    }.get(code[:1], "vehicle")
    if len(code) >= 2 and code[1] in {"1", "3"}:
        return f"Manufacturer-specific {system} fault; consult the vehicle service information"
    return f"Generic {system} fault; a detailed description is not yet in the RoadScan catalog"

