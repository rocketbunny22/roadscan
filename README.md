# RoadScan

RoadScan is a Linux OBD-II scanner written in Blood. It supports
ELM327 USB serial adapters, standard 11-bit SocketCAN with ISO-TP, and a
recorded demo. It reads supported PIDs, readiness, live data, VINs and stored,
pending and permanent diagnostic codes. The dashboard also offers
[guarded code clearing](#clear-emissions-codes). CLI scans remain read-only.

![RoadScan dashboard with simulated readings and a stored code](docs/native-dashboard.png)

## Install on Linux

### Run the x86-64 AppImage

If you have `RoadScan-native-x86_64.AppImage`, run these commands from its
directory. Locally built images are in `dist/`. The image bundles Qt and
SQLite. You do not need Python, Blood, or a vehicle to try the demo.

```bash
chmod +x RoadScan-native-x86_64.AppImage
./RoadScan-native-x86_64.AppImage demo
./RoadScan-native-x86_64.AppImage --demo
```

The first demo prints JSON with a recorded P0133 code. The second opens the
dashboard. Click **Scan vehicle** to see the recording. **Clear codes** stays
disabled in demo mode. If FUSE is unavailable, run
`./RoadScan-native-x86_64.AppImage --appimage-extract-and-run --demo`.

To keep the app on your PATH without replacing an existing Python installation,
install the image under a separate name.

```bash
install -Dm755 RoadScan-native-x86_64.AppImage "$HOME/.local/bin/roadscan-native"
export PATH="$HOME/.local/bin:$PATH"
roadscan-native gui --demo
```

### Build from source

Run the commands from the repository root. Install Clang 16+, a C++17 compiler,
Make, pkg-config, Qt 6 Widgets and SQLite with JSON support. For Arch Linux use

```bash
sudo pacman -S --needed base-devel clang qt6-base sqlite curl python
```

For Ubuntu 24.04 use

```bash
sudo apt update
sudo apt install build-essential clang pkg-config qt6-base-dev qt6-qpa-plugins libsqlite3-dev curl python3
```

Check `blood --version`. If [Blood 0.0.19](https://github.com/anomalyco/blood/releases/tag/v0.0.19)
is missing, download and review the official installer, then install the version
used by CI. This selects the new toolchain for your user account.

```bash
installer="$(mktemp)"
curl -fsSL https://raw.githubusercontent.com/anomalyco/blood/v0.0.19/tools/install/install.sh -o "$installer"
less "$installer"
sh "$installer" --version 0.0.19
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

Build the native bindings and executable together. Run the demo and tests
before connecting a vehicle.

```bash
make -C native
./native/roadscan demo
./native/roadscan gui --demo
make -C native test
```

The executable has no Python dependency. Tests use Python 3.11+ to simulate a
serial adapter and run CLI checks. Qt tests run offscreen. Blood implements
diagnostics, transport state, history, exports and dashboard logic. C and C++
bind Linux I/O, SQLite and Qt. Rebuild with Make after editing bindings.

## Scan and review history

Only connect to a safely parked vehicle. Use normal device permissions.
RoadScan does not configure the CAN interface. Launch `gui` without arguments
for verified USB adapter discovery or choose a transport explicitly.

```bash
./native/roadscan gui
./native/roadscan gui --can-channel can0
./native/roadscan scan --serial-port /dev/ttyUSB0 --baud 38400
./native/roadscan scan --can-channel can0
./native/roadscan history --limit 20
./native/roadscan export --format csv --output scans.csv
./native/roadscan export --format json --output scans.json
```

The default serial speed is 38400 baud. Discovery also tries 115200 and 9600.
The dashboard runs discovery, scans and monitoring in child processes.
Real scans use the existing SQLite database at `~/.local/share/roadscan/scans.db`.
Demo scans and monitoring do not write history. Exports may contain VINs.
See [hardware validation](docs/compatibility.md) for the current test scope.

## Clear emissions codes

**Only use this after recording the information you need.** Mode 04 can erase
stored and pending emissions codes, freeze frames and monitor results across
multiple controllers. It resets inspection readiness and cannot repair faults.
See the [Snap-on service mode guide](https://www.snapon.com/DiagnosticsManuals/SolusPlus%20AU/Content/Common/SMX_Scanner/OBDII%20Service%20Modes.htm).
[Permanent codes](https://www.bar.ca.gov/obd-test-reference) remain until the
vehicle verifies the fault has been resolved.

1. Park safely, switch the engine off and keep the ignition on. Open the
   dashboard with a real adapter and click **Scan vehicle**.
2. Review the VIN and codes. Stop live monitoring. **Clear codes** requires
   a VIN and at least one stored or pending code.
3. Select **Clear codes**, check the vehicle and adapter in the dialog,
   tick the parked/engine-off confirmation and type exactly `CLEAR`.
   Select **Cancel** to leave without sending the command.
4. Keep the vehicle stationary with the engine off until verification ends.
   RoadScan saves a fresh snapshot, checks identity and requires zero RPM and
   speed. Missing data, scan warnings or a failed save block the request.
5. Review the status and history. RoadScan sends at most one request and saves
   a verification scan after acknowledgement. If the outcome is unknown,
   run a fresh scan. Do not repeat the request automatically.

The snapshot cannot restore erased records. See the [safety design](docs/clearing.md)
and [hardware validation notes](docs/compatibility.md).

## Build a Linux AppImage

With qmake6 and appimagetool available, run the following commands from the
repository root. The tool may download its Linux runtime during packaging.
For an offline build, set `APPIMAGE_RUNTIME` to a local runtime file for the
target architecture.

```bash
APPIMAGETOOL=/path/to/appimagetool ./packaging/build-native-appimage.sh
./dist/RoadScan-native-x86_64.AppImage --demo
./dist/RoadScan-native-x86_64.AppImage demo
```

The first launch command opens the dashboard. The second prints JSON.
The image bundles Qt and SQLite and uses host Linux graphics and system
libraries. Build on the oldest distribution you intend to support.

## Original Python application

The original implementation remains available for comparison. The instructions
below apply only to that version, including its guarded code-clearing feature.

<details>
<summary>Python setup, safety model and packaging</summary>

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

</details>
