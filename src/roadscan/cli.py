from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from roadscan.demo import demo_transport
from roadscan.service import DiagnosticService
from roadscan.storage import ScanHistory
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
    gui = commands.add_parser("gui", help="Launch the desktop dashboard")
    gui.add_argument("--demo", action="store_true", help="Use the recorded session")
    gui.add_argument("--serial-port")
    return parser


def _run_scan(transport) -> int:
    with transport:
        result = DiagnosticService(transport).scan()
    try:
        ScanHistory(Path.home() / ".local/share/roadscan/scans.db").save(result)
    except (OSError, sqlite3.Error) as error:
        # A diagnostic scan remains useful in restricted or portable environments.
        # Do not make a read-only scan fail solely because history storage is unavailable.
        print(f"Warning: could not save local scan history: {error}", file=sys.stderr)
    print(json.dumps(result.as_dict(), indent=2))
    return 0


def main() -> int:
    args = _parser().parse_args()
    if args.command == "demo":
        return _run_scan(demo_transport())
    if args.command == "scan":
        transport = (
            Elm327Transport(args.serial_port)
            if args.serial_port
            else SocketCanTransport(args.can_channel)
        )
        return _run_scan(transport)
    from roadscan.ui import run_gui

    transport = (
        demo_transport()
        if args.demo
        else Elm327Transport(args.serial_port)
        if args.serial_port
        else None
    )
    return run_gui(transport)


if __name__ == "__main__":
    raise SystemExit(main())
