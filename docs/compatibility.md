# Hardware compatibility checklist

RoadScan’s automated tests use deterministic replay and fake CAN/serial
transcripts. Real hardware validation is intentionally tracked separately because
it requires a parked vehicle and a representative adapter.

Before calling an adapter supported, record:

- adapter model, firmware version, transport (ELM327 serial or SocketCAN), and baud rate;
- Linux distribution, kernel, and serial/CAN device permissions;
- successful initialization and clean disconnect;
- Mode 01 supported-PID ranges, live values, VIN, and all three DTC modes;
- multi-frame VIN/DTC behavior and no-data/negative-response handling.

| Adapter / vehicle | Transport | Initialization | PID/DTC/VIN | ISO-TP | Result |
|---|---|---|---|---|---|
| OBDLink EX / undisclosed CAN vehicle | ELM327 serial, 115200 baud | Pass | PID/readiness pass; DTC/VIN parser fixes pending rerun | 20-byte VIN captured | Partial |

Generic read-only services are the normal test scope. Mode 04 clearing must be tested
separately, on a safely parked vehicle with the engine off, only after saving any
diagnostic information that must be retained. Never use RoadScan to actuate devices or
transmit arbitrary CAN traffic.

## Blood build

The results above refer to the original Python application. The native Blood
build has been exercised on Linux x86-64 with a simulated 38400-baud ELM327
pseudo-terminal, replay data and synthetic CAN frames. Serial initialization,
read-only requests, multiple ECU values, DTC decoding and ISO-TP reassembly
were checked without a vehicle. Physical adapter and bus validation are pending.

The native Mode 04 workflow uses a simulated ELM327 on a pseudo-terminal.
It has not been validated on a physical vehicle. Do not infer hardware support
from a successful replay or a positive acknowledgement. See the
[Mode 04 safety design](clearing.md) for the preconditions and stop conditions.
