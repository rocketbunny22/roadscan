"""Offline persistence, legacy records and share-safe native exports."""

import csv
import json
import os
import resource
import signal
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import native_integration

BINARY = Path(__file__).resolve().parents[1] / "native" / "roadscan"
SYNTHETIC_ID = "A" * 17


def limit_output() -> None:
    """Allow a partial first write, then fail like a full filesystem."""
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (10, 10))


class Storage(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.home / ".local/share/roadscan/scans.db"
        self.output = self.home / "result.txt"

    def cli(
        self, *args: str, status: int = 0, limit: bool = False
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [BINARY, *args],
            cwd=self.home,
            capture_output=True,
            check=False,
            timeout=6,
            env={"HOME": str(self.home), "PATH": os.defpath, "LC_ALL": "C.UTF-8"},
            preexec_fn=limit_output if limit else None,
            text=True,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn(SYNTHETIC_ID, result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
        return result

    def fixture(self) -> None:
        self.cli("history")
        with closing(sqlite3.connect(self.db)) as db:
            for i in (1, 2):
                row = {
                    "started_at": f"2020-01-0{i}T00:00:00Z",
                    "vin": SYNTHETIC_ID,
                    "adapter_name": "\t=Example",
                    "supported_pids": [5],
                    "readiness": None,
                    "live_values": [
                        {
                            "label": "Coolant",
                            "value": 0,
                            "unit": "°C",
                            "observed_at": "2020-01-01T01:23:45Z",
                            "source": "ECU 7E8",
                        }
                    ],
                    "trouble_codes": [
                        {"code": "P0133", "status": "stored", "description": "Example"}
                    ],
                    "warnings": [
                        "Could not read pending DTCs",
                        "Input\n\x1b[0m " + SYNTHETIC_ID.lower(),
                    ],
                }
                db.execute(
                    "INSERT INTO scans(started_at,vin,payload) VALUES (?,?,?)",
                    (row["started_at"], row["vin"], json.dumps(row)),
                )
            db.commit()

    def test_private_files_and_compatible_redaction(self) -> None:
        self.fixture()
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.db.parent.stat().st_mode & 0o777, 0o700)
        self.output.write_text("older file")
        self.output.chmod(0o644)
        for fmt in ("json", "csv"):
            self.cli("export", "--format", fmt, "--output", str(self.output))
            self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
            data = self.output.read_text()
            self.assertNotIn(SYNTHETIC_ID, data.upper())
            if fmt == "csv":
                with self.output.open(newline="") as src:
                    first, second = csv.DictReader(src)
                self.assertEqual(first["adapter_name"], "'\t=Example")
                self.assertEqual(second["id"], "1")
                self.assertEqual(json.loads(first["live_values"])[0]["unit"], "°C")
            else:
                self.assertEqual(json.loads(data)[0]["vin"], "*" * 13 + "AAAA")
        self.assertEqual(json.loads(self.cli("history").stdout)[0]["vin"], SYNTHETIC_ID)

    def test_single_report_has_identity_scope_and_partial_results(self) -> None:
        self.fixture()
        self.cli("report", "--output", str(self.output))
        data = self.output.read_text()
        for item in ("2020-01-02", "Coolant  0 °C", "P0133", "pending\n  Unavailable", "Scope"):
            self.assertIn(item, data)
        self.assertNotIn(SYNTHETIC_ID, data.upper())
        self.assertIn("ECU 7E8", data)
        self.assertIn("2020-01-01T01:23:45Z", data)
        self.assertNotIn("\x1b", data)
        self.assertIn("Input  [0m", data)
        result = self.cli("report", "--output", str(self.output), "--include-vin", "--id", "1")
        self.assertIn("VIN", result.stderr)
        self.assertIn("2020-01-01", self.output.read_text())
        self.assertIn(SYNTHETIC_ID, self.output.read_text())
        self.cli("report", "--output", str(self.output), "--id", "999", status=2)
        self.assertIn("2020-01-01", self.output.read_text())

    def test_partial_reports_do_not_imply_successful_dtc_checks(self) -> None:
        self.fixture()
        with closing(sqlite3.connect(self.db)) as db:
            valid = {"status": "stored", "code": "P0133"}
            for row in (
                {"trouble_codes": []},
                {"warnings": [None], "trouble_codes": []},
                {"warnings": [], "trouble_codes": [valid, {"status": "mystery", "code": "P0042"}]},
                {"warnings": [], "trouble_codes": [valid, {"status": "stored", "code": 12}]},
                {"warnings": [], "trouble_codes": [valid, None]},
            ):
                db.execute("UPDATE scans SET payload=? WHERE id=2", (json.dumps(row),))
                db.commit()
                self.cli("report", "--output", str(self.output))
                text = self.output.read_text()
                self.assertNotIn("No codes recorded", text)
                self.assertIn("Unavailable or incomplete", text)
                if valid in row["trouble_codes"]:
                    self.assertIn("P0133", text)

    def test_vin_in_metadata_key_is_redacted_without_authoritative_vin(self) -> None:
        self.fixture()
        payload = {"live_values": [{"extra": {SYNTHETIC_ID: "metadata"}}]}
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE scans SET vin=NULL,payload=?", (json.dumps(payload),))
            db.commit()
        for fmt in ("json", "csv"):
            self.cli("export", "--format", fmt, "--output", str(self.output))
            self.assertNotIn(SYNTHETIC_ID, self.output.read_text())
            self.assertIn("*" * 13 + "AAAA", self.output.read_text())

    def test_oversized_code_list_cannot_poison_history(self) -> None:
        self.fixture()
        probe = native_integration.NativeIntegration()
        self.addCleanup(probe.doCleanups)
        probe.home = self.home
        probe.db = self.db
        # Three legal-size headerless ECU replies produce >4096 codes.
        replies = "\r".join(["43" + "0133" * 1400] * 3)
        with patch.dict(native_integration.REPLIES, {"03": replies}):
            result = probe.serial_scan()
        self.assertGreater(len(json.loads(result.stdout)["trouble_codes"]), 4096)
        self.assertIn("could not save", result.stderr)
        self.assertEqual(len(json.loads(self.cli("history").stdout)), 2)

    def test_existing_database_is_not_an_export_target(self) -> None:
        self.fixture()
        parent = self.home / "alias"
        parent.symlink_to(self.db.parent)
        self.output.symlink_to(self.db)
        for dest in (self.db, self.output, parent / self.db.name):
            self.cli("export", "--output", str(dest), status=2)
        for suffix in ("-wal", "-journal", "-shm"):
            self.cli("export", "--output", str(self.db) + suffix, status=2)
        self.assertTrue(self.output.is_symlink())
        self.assertEqual(len(json.loads(self.cli("history").stdout)), 2)

    def test_linked_storage_and_nonregular_targets_are_rejected(self) -> None:
        self.db.parent.mkdir(parents=True)
        self.db.symlink_to(self.output)
        self.cli("history", status=2)
        self.assertFalse(self.output.exists())
        self.db.unlink()
        self.fixture()
        os.mkfifo(self.output)
        self.cli("export", "--output", str(self.output), status=2)
        self.assertTrue(self.output.is_fifo())

    def test_ignored_insert_is_reported_without_losing_diagnostics(self) -> None:
        self.fixture()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute(
                "CREATE TRIGGER ignore_scan BEFORE INSERT ON scans BEGIN SELECT RAISE(IGNORE); END"
            )
            db.commit()
        # Reuse the existing PTY fixture without connecting any physical devices.
        probe = native_integration.NativeIntegration()
        self.addCleanup(probe.doCleanups)
        probe.home = self.home
        probe.db = self.db
        result = probe.serial_scan()
        self.assertIn("not saved", result.stderr)
        self.assertIn("P0133", result.stdout)
        self.assertEqual(len(json.loads(self.cli("history").stdout)), 2)

    def test_exclusive_lock_does_not_hang_or_overwrite(self) -> None:
        self.fixture()
        self.output.write_text("previous")
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("BEGIN EXCLUSIVE")
            result = self.cli("export", "--output", str(self.output), status=2)
            self.assertIn("locked", result.stderr)
        self.assertEqual(self.output.read_text(), "previous")
        self.cli("history")

    def test_invalid_and_oversized_records_fail_closed(self) -> None:
        self.fixture()
        self.output.write_text("previous")
        with closing(sqlite3.connect(self.db)) as db:
            for invalid in (
                "[",
                "null",
                "[]",
                '{"vin":null,"vin":"other"}',
                json.dumps({"padding": "a" * 1048576}),
            ):
                db.execute("UPDATE scans SET payload=? WHERE id=2", (invalid,))
                db.commit()
                self.cli("export", "--output", str(self.output), status=2)
                self.assertEqual(self.output.read_text(), "previous")
            db.execute("UPDATE scans SET payload=CAST(x'7B2278223A22FF227D' AS TEXT) WHERE id=2")
            db.commit()
            self.cli("history", status=2)
        self.cli("report", "--id", "1", "--output", str(self.output))
        self.assertIn("2020-01-01", self.output.read_text())

    def test_failed_write_preserves_destination_and_cleans_temporary_file(self) -> None:
        self.fixture()
        self.output.write_text("previous")
        self.cli("export", "--output", str(self.output), limit=True, status=2)
        self.assertEqual(self.output.read_text(), "previous")
        self.assertEqual(list(self.home.glob(".roadscan-*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
