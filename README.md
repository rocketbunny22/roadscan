# RoadScan

> **Experimental • simulation only. Release blocked pending [safety review](docs/SAFETY_REVIEW.md).** Existing guarded clearing remains available outside demo. Use the explicit demo commands below. Launching without arguments can start USB discovery.

[Build evidence](docs/BUILD_STATUS.md) · [Release notes](docs/RELEASE_NOTES.md) · [Compatibility](docs/compatibility.md) · [Roadmap](docs/ROADMAP.md)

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
sha256sum -c RoadScan-native-x86_64.AppImage.sha256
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

Use a trusted checksum. To uninstall this copy, remove only
`~/.local/bin/roadscan-native`. Local history and saved reports remain.
For systems without FUSE, add `--appimage-extract-and-run` before either
demo command. If Qt cannot load a display plugin, check the session type and
installed system libraries. A build from a newer system may require newer glibc.

### Build from source

Run the commands from the repository root. Install Clang 16+, a C++17 compiler,
Make, pkg-config, Qt 6 Widgets and SQLite with JSON support. For Arch Linux use

```bash
sudo pacman -S --needed base-devel clang qt6-base sqlite curl python
```

For Ubuntu 24.04 use

```bash
sudo apt update
sudo apt install build-essential clang pkg-config qt6-base-dev qt6-qpa-plugins qt6-wayland libsqlite3-dev curl python3
```

Check `blood --version`. If [Blood 0.0.19](https://github.com/anomalyco/blood/releases/tag/v0.0.19)
is missing, use the pinned Linux x86-64 archive from CI in a new directory.
Keep the compiler with its standard library and notices.

```bash
mkdir -p build
tools="$(mktemp -d "$PWD/build/blood.XXXXXXXX")"
curl -fLsS --retry 3 https://github.com/anomalyco/blood/releases/download/v0.0.19/blood-0.0.19-linux-x86_64.tar.gz -o "$tools/blood.tar.gz" &&
  echo "1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8  $tools/blood.tar.gz" | sha256sum -c - &&
  tar -xzf "$tools/blood.tar.gz" -C "$tools" &&
  chmod +x "$tools/blood" &&
  export PATH="$tools:$PATH"
blood --version
```

With Blood 0.0.19 on PATH, build the bindings and executable together.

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

In `gui --demo`, click **Scan vehicle**, then **Scan report…** to preview
and optionally save the masked snapshot. Demo does not read or write scan
history. Monitoring does not record sessions.

For existing local history the desktop lists the latest 50 scans with a
filter and masked report preview. These native CLI examples use saved data.

```bash
./native/roadscan history --limit 20
./native/roadscan report --output latest.txt
./native/roadscan report --id 1 --output first.txt
./native/roadscan export --format csv --output scans.csv
./native/roadscan export --format json --output scans.json
```

**Private data.** Scan and history JSON, the history viewer and the shared
`~/.local/share/roadscan/scans.db` can contain complete VINs. Storage is local
and unencrypted. Back up the database privately. The app does not expire or
delete history. Check existing file permissions. New exports replace writable
regular files atomically with owner-only access. Use a fresh destination.
Native reports and exports mask VINs by default, retaining the last four
characters. Only add `--include-vin` when you intend to retain full identifiers.
Review free text, paths and dates before sharing. CSV includes spreadsheet
formula protection. These defaults apply to the native app only.

History reads are bounded to 1 MiB per row, 8 MiB and 8,192 rows per query.
Reduce the history limit or request a single report if exceeded. For a busy
database, close other writers and retry. A save warning means the displayed
scan may exist only in memory. Use **Scan report…** before another scan.

The existing hardware CLI syntax is listed in `./native/roadscan --help`.
Serial defaults to 38400 baud. Discovery can also try 115200 and 9600.
For access errors, check device ownership and group membership. Avoid running
as root. Stop other adapter users on a busy link. RoadScan does not configure
CAN interfaces. Physical validation remains [pending](docs/compatibility.md).

## Monitor live PIDs

After scanning, choose one to four observed numeric signals and select
**Monitor live**. Each menu shows the hexadecimal Mode 01 PID. Stop before
changing the selection. The scan table includes text and multiple-controller
values. Monitoring polls the selected signals, with a table fallback for
text-only results. Filter by sensor name. The displayed rate measures received
batches. Each batch is followed by a 0.5 to 2 second pause. A reading older
than five seconds is marked stale. Missing or ambiguous samples leave gaps.

Each graph and its minimum and maximum cover the most recent 60 samples from
this monitoring session. Each point represents one poll, and the interval
depends on the adapter and how many PIDs the vehicle supports. Dial endpoints
are display scales, not fault thresholds. The number shows the actual reading
even if the arc reaches the end of the scale. **Multiple** means controllers
reported different values. **No reading** means the current poll omitted that
sensor. **Stop** freezes the last sample. Restart monitoring to reset the trends.

Try this with `./native/roadscan gui --demo`. The scan uses the recorded
snapshot and monitoring simulates changing sensor values without hardware.

## Clear emissions codes

The existing guarded Mode 04 workflow remains in the dashboard outside demo.
It can erase diagnostic evidence. **Do not test clearing on a vehicle.**
See the [existing design](docs/clearing.md) and [release block](docs/SAFETY_REVIEW.md).

## Build a Linux AppImage

From the repository root with the native toolchain and qmake6 installed,
install `rsvg-convert` (Arch `librsvg`, Ubuntu `librsvg2-bin`) and fetch pinned tools once into a new directory. The build rechecks both hashes.
If a pinned asset expires, stop and review its replacement before updating the
manifest. Offline builds can point `APPIMAGETOOL` and `APPIMAGE_RUNTIME` at
the same verified files.

```bash
mkdir -p build
./packaging/fetch-native-tools.sh build/native-tools
./packaging/build-native-appimage.sh
(cd dist && sha256sum -c RoadScan-native-x86_64.AppImage.sha256)
./packaging/smoke-native.sh dist/RoadScan-native-x86_64.AppImage
```

The smoke test extracts the demo into an isolated home and checks offscreen
startup. Set `ROADSCAN_TEST_X11=1` or `ROADSCAN_TEST_WAYLAND=1` in a matching
desktop session for a brief visible startup test. Host system libraries and
graphics drivers are required. Build on the oldest targeted distribution.
Review the [release checklist](docs/RELEASE_CHECKLIST.md) before distribution.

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
