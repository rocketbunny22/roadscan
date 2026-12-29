"""Black-box tests for the native scanner. Use synthetic pseudo-terminals exclusively."""

import fcntl
import json
import os
import pty
import select
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from native_integration import BINARY, INITIALIZE, REPLIES


class TransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(self.close_master)
        self.slave = slave
        self.tty = os.ttyname(slave)
        self.expected = {**INITIALIZE, **REPLIES}

    def close_master(self) -> None:
        if self.master >= 0:
            os.close(self.master)
            self.master = -1

    def start(self, port: str | None = None, *, monitor: bool = False) -> subprocess.Popen:
        task = subprocess.Popen(
            [BINARY, "_monitor", "--serial-port", self.tty, "--pids", "[12]"]
            if monitor
            else [BINARY, "scan", "--serial-port", port or self.tty],
            cwd=self.home,
            env={"HOME": str(self.home), "PATH": os.defpath, "LC_ALL": "C.UTF-8"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.reap, task)
        return task

    @staticmethod
    def reap(task: subprocess.Popen) -> None:
        if task.poll() is None:
            task.kill()
        task.communicate(timeout=3)

    def receive(self) -> str:
        command = b""
        while not command.endswith(b"\r"):
            self.assertTrue(select.select([self.master], [], [], 3)[0], command)
            command += os.read(self.master, 32)
            self.assertLessEqual(len(command), 8)
        return command[:-1].decode("ascii")

    def result(self, task: subprocess.Popen, status: int) -> str:
        data, error = task.communicate(timeout=5)
        self.assertEqual(task.returncode, status, error)
        if status:
            self.assertFalse(data)
            return error
        return data

    def scan(self, replacements: dict[str, str], split: bool = False) -> dict:
        task = self.start()
        for expected, response in self.expected.items():
            command = self.receive()
            self.assertEqual(command, expected)
            wire = (replacements.get(command, response) + "\r>").encode("ascii")
            if split:
                for byte in wire:
                    os.write(self.master, bytes([byte]))
            else:
                os.write(self.master, wire)
        return json.loads(self.result(task, 0))

    def test_selected_monitor_stops_and_releases_port(self) -> None:
        task = self.start(monitor=True)
        for command, reply in INITIALIZE.items():
            self.assertEqual(self.receive(), command)
            os.write(self.master, (reply + "\r>").encode())
        for _ in range(2):
            self.assertEqual(self.receive(), "010C")
            os.write(self.master, b"410C1AF8\r>")
            self.assertTrue(select.select([task.stdout], [], [], 3)[0])
            values = json.loads(task.stdout.readline())
            self.assertEqual([item["key"] for item in values], ["rpm"])
            self.assertEqual(datetime.fromisoformat(values[0]["observed_at"]).tzinfo, UTC)
        task.terminate()
        task.communicate(timeout=2)
        self.assertFalse(select.select([self.master], [], [], 0.65)[0])
        self.assertFalse((self.home / ".local").exists())
        self.assertTrue(self.scan({})["live_values"])

    def test_counted_dtc_replies(self) -> None:
        result = self.scan({"03": "43010300", "07": "47010133", "0A": "4A020133"})
        self.assertEqual([code["code"] for code in result["trouble_codes"]], ["P0300", "P0133"])
        self.assertIn("permanent", " ".join(result["warnings"]))

    def test_busy_alias_released_after_cancel(self) -> None:
        task = self.start()
        self.assertEqual(self.receive(), "ATZ")
        alias = self.home / "by-id"
        alias.symlink_to(self.tty)
        self.assertIn("busy", self.result(self.start(str(alias)), 2).lower())
        self.assertFalse(select.select([self.master], [], [], 0.1)[0])
        task.terminate()
        task.communicate(timeout=3)
        fcntl.flock(self.slave, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(self.slave, fcntl.LOCK_UN)
        self.assertEqual(len(self.scan({})["live_values"]), 2)

    @unittest.skipIf(os.geteuid() == 0, "root bypasses file permissions")
    def test_permission_denied(self) -> None:
        path = self.home / "restricted"
        path.touch(mode=0)
        self.assertIn("permission denied", self.result(self.start(str(path)), 2))

    def test_invalid_device_is_untouched(self) -> None:
        path = self.home / "not-tty"
        path.write_bytes(b"existing")
        self.assertIn("not a serial device", self.result(self.start(str(path)), 2))
        self.assertEqual(path.read_bytes(), b"existing")

    def test_setup_rejects_non_acknowledgement(self) -> None:
        task = self.start()
        self.assertEqual(self.receive(), "ATZ")
        os.write(self.master, b"ELM327 v1.5\r>")
        self.assertEqual(self.receive(), "ATE0")
        os.write(self.master, b"NOT OK\r>")
        self.assertIn("rejected", self.result(task, 2))
        self.assertFalse(select.select([self.master], [], [], 0.1)[0])

    def test_disconnect_retains_partial_scan_and_marks_missing_modes(self) -> None:
        task = self.start()
        for command, reply in self.expected.items():
            self.assertEqual(self.receive(), command)
            if command == "03":
                self.close_master()
                break
            os.write(self.master, (reply + "\r>").encode())
        result = json.loads(self.result(task, 0))
        self.assertEqual(len(result["live_values"]), 2)
        warnings = " ".join(result["warnings"])
        self.assertIn("disconnected", warnings)
        self.assertIn("Could not read permanent DTCs", warnings)
        self.assertIsNone(result["vin"])

    def test_timeout_cannot_reuse_a_late_reply(self) -> None:
        task = self.start()
        for command, reply in self.expected.items():
            self.assertEqual(self.receive(), command)
            if command == "010C":
                os.write(self.master, b"410C00")
                self.assertTrue(select.select([self.master], [], [], 4)[0])
                self.assertEqual(os.read(self.master, 1), b"\x03")
                os.write(self.master, b"STOPPED\r>")
                continue
            os.write(self.master, (reply + "\r>").encode())
        result = json.loads(self.result(task, 0))
        self.assertFalse(result["live_values"])
        self.assertIn("timed out", result["warnings"][0])
        self.assertEqual(result["trouble_codes"][0]["code"], "P0133")

    def test_fragmented_serial_and_conflicting_replies(self) -> None:
        result = self.scan(
            {
                "03": "430000\r7F0311",
                "07": "NO DATA",
                "0A": "7F0A12",
                "0902": "490201" + "41" * 17 + "\r490201" + "42" * 17,
            },
            split=True,
        )
        self.assertIsNone(result["vin"])
        first, second = result["live_values"]
        self.assertEqual([first["value"], second["value"]], [1726, 1728])
        self.assertFalse(first.get("source"))
        self.assertEqual(datetime.fromisoformat(first["observed_at"]).tzinfo, UTC)
        warnings = " ".join(result["warnings"])
        for message in (
            "conflicting ECU readings",
            "Conflicting negative",
            "No ECU response",
            "NRC 0x12",
            "Conflicting VINs",
        ):
            self.assertIn(message, warnings)
        self.assertNotIn("A" * 17, warnings)

    def test_malformed_and_mismatched_data_cannot_appear_valid(self) -> None:
        result = self.scan(
            {
                "010C": "410D21",
                "03": "43",
                "07": "4A0000",
                "0A": "4A" * 5000,
                "0902": "014\r0: 4902",
            }
        )
        self.assertFalse(result["live_values"])
        self.assertFalse(result["trouble_codes"])
        self.assertIsNone(result["vin"])
        self.assertEqual(len(result["warnings"]), 5)
        self.assertIn("Unexpected service or PID", result["warnings"][0])
        self.assertIn("Oversized", result["warnings"][3])


if __name__ == "__main__":
    unittest.main()
