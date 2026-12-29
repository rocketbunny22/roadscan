"""Run with python3 tests/native_integration.py after building native/roadscan."""

import csv
import json
import os
import pty
import select
import sqlite3
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

BINARY = Path(__file__).resolve().parents[1] / "native" / "roadscan"
INITIALIZE = {
    "ATZ": "ELM327 v1.5",
    **dict.fromkeys(["ATE0", "ATL1", "ATS0", "ATH0", "ATSP0"], "OK"),
}
REPLIES = {
    "0100": "SEARCHING...\r41 00 80 10 00 00",
    "0101": "410181050500",
    "010C": "410C1AF8\r410C1B00",
    "03": "4301330000",
    "07": "470000",
    "0A": "4A0000",
    "0902": "014\r0: 490201414141\r1: 41414141414141\r2: 41414141414141",
}


class NativeIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.home / ".local/share/roadscan/scans.db"

    def cli(self, *args: str, status: int = 0) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [BINARY, *args],
            cwd=self.home,
            env={"HOME": str(self.home), "PATH": os.defpath, "LC_ALL": "C.UTF-8"},
            capture_output=True,
            check=False,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, status, (args, proc.stderr, proc.stdout))
        if status:
            self.assertTrue(proc.stderr.strip())
        return proc

    def serial_scan(self, *, reject: bool = False) -> subprocess.CompletedProcess[str]:
        """Supply only the expected ELM327 replies and record every request on a PTY."""
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        replies = {**INITIALIZE, **REPLIES}
        if reject:
            replies = {"ATZ": INITIALIZE["ATZ"], "ATE0": "OK", "ATL1": "?"}
        sent = []
        buffer = b""
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(
                self.cli, "scan", "--serial-port", os.ttyname(slave), status=2 if reject else 0
            )
            while not job.done():
                if not select.select([master], [], [], 0.05)[0]:
                    continue
                buffer += os.read(master, 1024)
                while b"\r" in buffer:
                    request, buffer = buffer.split(b"\r", 1)
                    command = request.decode("ascii").strip().upper()
                    sent.append(command)
                    os.write(master, (replies.get(command, "?") + "\r>").encode("ascii"))
            result = job.result()
        self.assertEqual(sent, list(replies))
        return result

    def test_demo_is_isolated(self) -> None:
        demo = json.loads(self.cli("demo").stdout)
        self.assertEqual(demo["adapter_name"], "Recorded vehicle session")
        self.assertEqual(demo["trouble_codes"][0]["code"], "P0133")
        values = {item["key"]: item["value"] for item in demo["live_values"]}
        self.assertEqual(values["engine_load"], 50.2)
        self.assertEqual(values["oxygen_sensors"], "B1S1, B2S1")
        self.assertFalse(self.db.exists())

    def test_serial_scan_history_and_exports(self) -> None:
        scan = json.loads(self.serial_scan().stdout)
        self.assertEqual(scan["warnings"], ["PID 0x0C: conflicting ECU readings"])
        self.assertEqual(scan["vin"], "A" * 17)
        self.assertEqual(scan["supported_pids"], [1, 12])
        self.assertTrue(scan["readiness"]["mil_on"])
        self.assertEqual([x["value"] for x in scan["live_values"]], [1726, 1728])
        self.assertEqual(scan["trouble_codes"][0]["code"], "P0133")
        with closing(sqlite3.connect(self.db)) as db:
            [(started, vin, payload)] = db.execute("SELECT started_at, vin, payload FROM scans")
            self.assertEqual((started, vin), (scan["started_at"], scan["vin"]))
            self.assertEqual(json.loads(payload), scan)
        history = json.loads(self.cli("history", "--limit", "1").stdout)
        self.assertEqual(history, [{"id": 1, **scan}])
        raw = self.cli("export", "--format", "json", "--output", "scans.json", "--include-vin")
        self.assertIn("VIN", raw.stderr)
        self.assertEqual(json.loads((self.home / "scans.json").read_text()), history)
        self.cli("export", "--format", "csv", "--output", "scans.csv", "--include-vin")
        with (self.home / "scans.csv").open(encoding="utf-8", newline="") as source:
            [row] = csv.DictReader(source)
        self.assertEqual(row["vin"], scan["vin"])
        for key in ("supported_pids", "readiness", "live_values", "trouble_codes", "warnings"):
            self.assertEqual(json.loads(row[key]), scan[key])

    def test_reads_existing_history_in_descending_order(self) -> None:
        self.db.parent.mkdir(parents=True)
        legacy = {
            "adapter_name": 'Example, "USB" adapter',
            "supported_pids": [],
            "readiness": None,
            "live_values": [],
            "trouble_codes": [],
            "warnings": ["No response\nTry again"],
        }
        with closing(sqlite3.connect(self.db)) as db:
            db.execute(
                "CREATE TABLE scans (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, "
                "vin TEXT, payload TEXT NOT NULL)"
            )
            for day in (1, 2):
                timestamp = f"2020-01-0{day}T00:00:00+00:00"
                record = dict(legacy, started_at=timestamp, vin=None)
                db.execute(
                    "INSERT INTO scans (started_at, vin, payload) VALUES (?, NULL, ?)",
                    (timestamp, json.dumps(record)),
                )
            db.commit()
        self.assertEqual(
            json.loads(self.cli("history", "--limit", "1").stdout), [dict(record, id=2)]
        )
        self.cli("export", "--format", "csv", "--output", "history.csv")
        with (self.home / "history.csv").open(encoding="utf-8", newline="") as source:
            latest, earlier = csv.DictReader(source)
        self.assertEqual([latest["id"], earlier["id"]], ["2", "1"])
        self.assertEqual(latest["vin"], "")
        self.assertEqual(latest["adapter_name"], legacy["adapter_name"])
        self.assertEqual(json.loads(latest["warnings"]), legacy["warnings"])
        self.assertIsNone(json.loads(latest["readiness"]))

    def test_rejected_adapter_stops_before_queries(self) -> None:
        self.serial_scan(reject=True)
        self.assertFalse(self.db.exists())

    def test_unwritable_history_preserves_scan(self) -> None:
        (self.home / ".local").write_text("not a directory")
        proc = self.serial_scan()
        self.assertIn("history", proc.stderr.lower())
        self.assertEqual(json.loads(proc.stdout)["vin"], "A" * 17)

    def test_shareable_outputs_and_explicit_identity(self) -> None:
        self.serial_scan()
        for kind, args in (("report", []), ("export", []), ("export", ["--format", "csv"])):
            with self.subTest(kind=kind, args=args):
                path = self.home / f"{kind}-{len(args)}"
                self.cli(kind, "--output", str(path), *args)
                self.assertNotIn("A" * 17, path.read_text())
                self.assertIn("P0133", path.read_text())
        self.cli("report", "--id", "2", "--output", "absent", status=2)
        self.assertFalse((self.home / "absent").exists())
        proc = self.cli("report", "--id", "1", "--include-vin", "--output", "private")
        self.assertIn("VIN", proc.stderr)
        self.assertIn("A" * 17, (self.home / "private").read_text())

    def test_worker_rejects_unbounded_or_conflicting_requests(self) -> None:
        for pids in ("[]", "[0]", "[12,12]", "[3,4,5,6,7]", "[255]", "[" * 200):
            self.cli("_monitor", "--demo", "--pids", pids, status=2)
        for args in (
            ("_discover", "--demo"),
            ("_monitor", "--demo", "--serial-port", "/missing", "--pids", "[12]"),
            ("_monitor", "--demo", "--pids", "[12]", "--clear"),
            ("scan", "--demo"),
            ("clear",),
            ("demo", "--can-channel", "can0"),
            ("export", "--output", "a", "--output", "b"),
            ("report", "--id", "0", "--output", "a"),
        ):
            self.cli(*args, status=2)
        self.assertFalse(self.db.exists())

    def test_history_cannot_erase_a_successful_insert_via_trigger(self) -> None:
        self.serial_scan()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TRIGGER erase AFTER INSERT ON scans BEGIN DELETE FROM scans; END")
        result = self.serial_scan()
        self.assertIn("not saved", result.stderr)
        self.assertIn("P0133", result.stdout)
        self.assertEqual(len(json.loads(self.cli("history").stdout)), 1)

    def test_cli_errors(self) -> None:
        self.cli("scan", status=2)
        self.cli("scan", "--serial-port", str(self.home / "missing"), status=2)
        self.cli("history", "--limit", "0", status=2)
        self.cli("export", "--format", "csv", "--output", "missing/scans.csv", status=2)
        self.assertFalse((self.home / "missing").exists())


if __name__ == "__main__":
    unittest.main()
