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

## Native development snapshot • 2026-12-29

Release blocked pending [safety review](SAFETY_REVIEW.md). Only the demo and
synthetic fixtures are in scope. Previous Python observations above do not
establish native compatibility.

| Adapter | Link | Native physical result | Missing evidence |
| --- | --- | --- | --- |
| OBDLink EX | USB, 115200 baud | Not tested | Complete native rerun including VIN and all code groups |
| Generic ELM327 | USB, 38400 or verified adapter speed | Not tested | Firmware identity, response framing, disconnect |
| SocketCAN | Classic CAN, standard 11-bit IDs | Not tested | Configured interface, multi-ECU replies, ISO-TP |

### Future human validation

1. Wait for owner authorization, an approved read-only build and a person with
   permission to use the vehicle. Record artifact digest, OS, kernel, desktop,
   adapter model/firmware, baud or interface, protocol and coarse model year.
2. Keep the vehicle safely parked throughout. Follow the vehicle and adapter
   instructions. Stop on any uncertainty, unexpected behavior or warning.
   No driving, clearing, induced faults or changes to vehicle configuration.
3. Confirm discovery, connect once and compare supported signals, readiness,
   VIN match (yes/no only), stored, pending and permanent results with a trusted
   reader. Distinguish unsupported, unavailable and zero. Note multi-frame
   parsing and unexpected contradictions without recording raw replies.
4. Observe one then four supported signals if available, record approximate
   rate, stop, check clean disconnect and reopen. Verify history and review a
   masked report locally. Mark unobserved conditions untested.
5. Submit only sanitized observations using the [feedback form](../.github/ISSUE_TEMPLATE/adapter-report.md)
   through an owner-approved private channel. Do not attach the database.

## Desktop checks on the development host

| Environment | Evidence | Limits |
| --- | --- | --- |
| Omarchy x86-64, Qt 6.12.1 | PASS CLI extraction, Qt offscreen interaction at 1366×768, packaged offscreen 1.5x startup | Existing host libraries |
| X11 via xcb and Wayland | PASS packaged demo startup on both available displays | No full manual desktop walkthrough or separate Xorg session |
| FUSE launch | Not tested | No /dev/fuse, extraction fallback passed |
| Fresh Ubuntu 24.04 and Omarchy | Not tested | CI changes await execution |

See [build evidence](BUILD_STATUS.md) for the exact local binary and measurements.
