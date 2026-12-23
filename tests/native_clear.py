"""Exercise the temporary offscreen test build from native_ui.sh on a pseudo-terminal."""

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

from native_integration import INITIALIZE, REPLIES


class ClearIntegration(unittest.TestCase):
    def history(self) -> list[dict]:
        with closing(sqlite3.connect(self.db)) as db:
            return [
                json.loads(row[0]) for row in db.execute("SELECT payload FROM scans ORDER BY id")
            ]

    def exercise(self, scenario: str) -> str:
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = home / ".local/share/roadscan/scans.db"
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        sent = []
        replies = {
            **INITIALIZE,
            **REPLIES,
            "0100": "410080180000",
            "0101": "410181000000",
            "010C": "410C0000",
            "010D": "410D00",
            "04": "44",
        }
        buffer = b""
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(
                subprocess.run,
                ["./roadscan", "gui", "--serial-port", os.ttyname(slave)],
                env={
                    "HOME": str(home),
                    "PATH": os.defpath,
                    "QT_QPA_PLATFORM": "offscreen",
                    "ROADSCAN_TEST_CLEAR": scenario,
                    "LC_ALL": "C.UTF-8",
                },
                timeout=12,
                capture_output=True,
                text=True,
            )
            while not job.done():
                if not select.select([master], [], [], 0.05)[0]:
                    continue
                buffer += os.read(master, 1024)
                while b"\r" in buffer:
                    request, buffer = buffer.split(b"\r", 1)
                    command = request.decode("ascii")
                    sent.append(command)
                    reply = replies.get(command, "?")
                    if command == "04":
                        # Check persistence before allowing an acknowledgement.
                        self.before = self.history()
                        if scenario == "unknown":
                            reply = "NO DATA"
                        elif scenario == "mixed":
                            reply = "44\r7F0422"
                        elif scenario != "remaining":
                            replies.update({"0101": "410100000000", "03": "430000"})
                    if command == "0902":
                        scan_number = sent.count("0902")
                        if scenario == "vin" and scan_number == 2:
                            reply = "490201" + "42" * 17
                        if (scenario, scan_number) in {("storage", 2), ("post_storage", 3)}:
                            with closing(sqlite3.connect(self.db)) as db:
                                db.execute(
                                    "CREATE TRIGGER refuse BEFORE INSERT ON scans "
                                    "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
                                )
                    if command == "010D" and sent.count("010D") == 3 and scenario == "moving":
                        reply = "410D00\r410D01"
                    if command == "010C" and sent.count("010C") == 3 and scenario == "missing":
                        reply = "NO DATA"
                    os.write(master, (reply + "\r>").encode("ascii"))
            proc = job.result()
        self.assertEqual(proc.returncode, 0, (scenario, sent, proc.stderr))
        self.assertFalse(set(sent) - replies.keys())
        sent_once = scenario in {"success", "unknown", "mixed", "remaining", "post_storage"}
        self.assertEqual(sent.count("04"), int(sent_once))
        if scenario in {"moving", "missing"}:
            self.assertEqual(sent.count("010D"), 3)
        if scenario == "missing":
            self.assertEqual(sent.count("010C"), 3)
        if scenario in {"storage", "vin"}:
            self.assertEqual(sent.count("0902"), 2)
        if "04" in sent:
            offset = sent.index("04")
            self.assertEqual(sent[offset - 2 : offset], ["010D", "010C"])
            self.assertEqual(len(self.before), 2)
            self.assertEqual(self.before[1]["trouble_codes"][0]["code"], "P0133")
            self.assertIn("pre-clear", str(self.before[1]["warnings"]).lower())
        return proc.stderr.lower()

    def test_acknowledged_clear_saves_and_displays_verification(self) -> None:
        self.assertIn("clear acknowledged", self.exercise("success"))
        rows = self.history()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["trouble_codes"], [])
        self.assertIn("post-clear", str(rows[2]["warnings"]).lower())

    def test_verification_detects_remaining_code(self) -> None:
        status = self.exercise("remaining")
        self.assertIn("clear acknowledged", status)
        self.assertIn("codes remain", status)
        rows = self.history()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["trouble_codes"][0]["code"], "P0133")

    def test_acknowledged_clear_with_verification_save_failure(self) -> None:
        status = self.exercise("post_storage")
        self.assertIn("clear acknowledged", status)
        self.assertIn("could not save verification", status)
        self.assertEqual(len(self.history()), 2)

    def test_cancellation_stops_before_preflight(self) -> None:
        self.exercise("cancel")
        self.assertEqual(len(self.history()), 1)

    def test_failed_preconditions_never_send_clear(self) -> None:
        for scenario in ("vin", "storage", "moving", "missing"):
            with self.subTest(scenario=scenario):
                self.assertIn("clear blocked", self.exercise(scenario))

    def test_inconclusive_reply_never_retries(self) -> None:
        for scenario in ("unknown", "mixed"):
            with self.subTest(scenario=scenario):
                self.assertIn("unknown", self.exercise(scenario))


if __name__ == "__main__":
    unittest.main()
