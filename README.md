# RoadScan

RoadScan is a safe, Linux-first foundation for a desktop OBD-II scanner. Version 0.1
is intentionally read-only: it reads generic emissions data, VINs, and diagnostic
trouble codes. It does not clear faults, run actuator tests, program ECUs, or offer
arbitrary CAN transmission.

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
- CLI scan-history listing and JSON/CSV export

SocketCAN and ELM327 both run through the same read-only diagnostic service. SocketCAN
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

RoadScan does not configure CAN interfaces or transmit arbitrary CAN frames. Its only
SocketCAN transmissions are allowlisted OBD requests and the ISO-TP flow-control frame
needed to receive a multi-frame response.

## Safety model

The `ReadOnlyPolicy` only permits the query services used by the scanner. Future
write-capable features must be separately designed, reviewed, disabled by default, and
guarded by explicit user confirmation.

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
