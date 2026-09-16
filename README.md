# RoadScan

RoadScan is a safety-focused, Linux-first desktop OBD-II scanner. Normal diagnostics
are read-only and cover generic emissions data, VINs, and diagnostic trouble codes.
The desktop app also offers a separately guarded Mode 04 workflow for clearing
emissions-related diagnostic information. It does not run actuator tests, program
ECUs, or offer arbitrary CAN transmission.

## What is included

- A hardware-independent transport interface
- Verified USB OBD adapter discovery when the desktop app starts
- ELM327-compatible serial transport for USB adapters
- SocketCAN transport with standard 11-bit CAN and ISO-TP reassembly
- Recorded-response transport for repeatable development and demos
- Generic OBD-II modes 01, 03, 07, 09, and 0A
- Supported-PID handling, common live values, VINs, and DTC descriptions
- Local SQLite scan history
- A responsive PySide6 desktop dashboard with cancellable scans, live monitoring, and history
- Guarded Mode 04 clearing with typed confirmation and saved pre/post scans
- CLI scan-history listing and JSON/CSV export

SocketCAN and ELM327 both run through the same diagnostic service. SocketCAN
currently supports standard 11-bit OBD identifiers (functional requests at `0x7DF`,
responses `0x7E8`–`0x7EF`) and ISO-TP single- and multi-frame responses.

## Install and run

```bash
cd obd-scanner
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
roadscan demo
roadscan gui --demo
pytest
```

For a real ELM327-compatible USB adapter, find its serial device with
`ls /dev/ttyUSB* /dev/ttyACM*`, then run:

```bash
roadscan scan --serial-port /dev/ttyUSB0
```

The adapter must be connected with the vehicle safely parked. USB serial access should
be granted through a normal `dialout`-style group or a narrowly scoped udev rule; do
not run the application as root.

For a SocketCAN interface that is already configured by the system or adapter driver:

```bash
roadscan scan --can-channel can0
roadscan gui --can-channel can0
```

RoadScan does not configure CAN interfaces or transmit arbitrary CAN frames. Its
SocketCAN transmissions are allowlisted generic OBD requests and the ISO-TP
flow-control frames needed to receive multi-frame responses.

## Safety model

The `ReadOnlyPolicy` continues to permit only query services. Code clearing is not
added to that allowlist: a separate policy accepts only the exact, parameterless Mode
04 request, and only the guarded desktop workflow calls it. Clearing is disabled until
a scan succeeds and requires the user to confirm the vehicle is parked with the engine
off and ignition on by typing `CLEAR`. RoadScan then saves a fresh pre-clear scan,
rejects measured nonzero RPM or speed, sends Mode 04 once, requires a positive
acknowledgement, and saves a verification scan.

Clearing codes does not repair a fault. It can erase stored and pending DTCs,
freeze-frame data, and emissions readiness results. Permanent DTCs may remain until
the vehicle's own criteria are satisfied. Do not use this feature before recording
information needed for diagnosis or emissions inspection.

## Build a standalone AppImage

The build creates one executable that includes RoadScan, Python, and its Python
dependencies. Build on the oldest supported Linux distribution to maximize compatibility.

```bash
sudo pacman -S appimagetool  # or obtain appimagetool for your distribution
cd obd-scanner
chmod +x packaging/build-appimage.sh
./packaging/build-appimage.sh
./dist/RoadScan-x86_64.AppImage
```

If `appimagetool` is stored elsewhere, pass its path without installing it globally:

```bash
APPIMAGETOOL=/path/to/appimagetool ./packaging/build-appimage.sh
```

The result is written to `dist/`. The script builds in `build/appimage/`; it does not
modify your development environment. Its pip step needs network access the first time.

## Development roadmap

1. Validate ELM327 and SocketCAN against real hardware and add captures from several vehicle makes.
2. Package with AppImage and publish the adapter compatibility matrix (see `docs/compatibility.md`).
