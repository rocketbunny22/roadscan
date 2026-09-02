from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from roadscan.demo import demo_transport
from roadscan.errors import RoadScanError
from roadscan.service import DiagnosticService
from roadscan.storage import DEFAULT_HISTORY_PATH, ScanHistory
from roadscan.transports.elm327 import Elm327Transport
from roadscan.transports.socketcan import SocketCanTransport


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="roadscan", description="Safe, read-only OBD-II scanner")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Run a recorded diagnostic session")
    scan = commands.add_parser("scan", help="Scan through an ELM327 adapter or SocketCAN interface")
    transport = scan.add_mutually_exclusive_group(required=True)
    transport.add_argument("--serial-port", help="ELM327-compatible serial device")
    transport.add_argument("--can-channel", help="SocketCAN interface, for example can0")
    history = commands.add_parser("history", help="Show saved scan history")
    history.add_argument("--limit", type=int, default=20)
    export = commands.add_parser("export", help="Export saved scan history")
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--output", required=True)
    gui = commands.add_parser("gui", help="Launch the desktop dashboard")
    gui_transport = gui.add_mutually_exclusive_group()
    gui_transport.add_argument("--demo", action="store_true", help="Use the recorded session")
    gui_transport.add_argument("--serial-port")
    gui_transport.add_argument("--can-channel", help="Use a SocketCAN interface, for example can0")
    return parser


def _run_scan(transport, save_history: bool = True) -> int:
    with transport:
        result = DiagnosticService(transport).scan()
    if save_history:
        try:
            ScanHistory(DEFAULT_HISTORY_PATH).save(result)
        except (OSError, sqlite3.Error) as error:
            # A diagnostic scan remains useful in restricted or portable environments.
            # Do not make a read-only scan fail solely because history storage is unavailable.
            print(f"Warning: could not save local scan history: {error}", file=sys.stderr)
    print(json.dumps(result.as_dict(), indent=2))
    return 0


def _main() -> int:
    args = _parser().parse_args()
    if args.command == "demo":
        return _run_scan(demo_transport(), save_history=False)
    if args.command == "scan":
        transport = (
            Elm327Transport(args.serial_port)
            if args.serial_port
            else SocketCanTransport(args.can_channel)
        )
        return _run_scan(transport)
    if args.command == "history":
        print(json.dumps(ScanHistory(DEFAULT_HISTORY_PATH).list(args.limit), indent=2))
        return 0
    if args.command == "export":
        history = ScanHistory(DEFAULT_HISTORY_PATH)
        output = Path(args.output)
        if args.format == "csv":
            count = history.export_csv(output)
        else:
            count = history.export_json(output)
        print(f"Exported {count} scans to {output}")
        return 0
    from roadscan.ui import run_gui

    if args.demo:
        transport = demo_transport()
    elif args.serial_port:
        transport = Elm327Transport(args.serial_port)
    elif args.can_channel:
        transport = SocketCanTransport(args.can_channel)
    else:
        transport = None
    return run_gui(transport, save_history=not args.demo)


def main() -> int:
    try:
        return _main()
    except (RoadScanError, OSError, sqlite3.Error, ValueError) as error:
        print(f"roadscan: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
