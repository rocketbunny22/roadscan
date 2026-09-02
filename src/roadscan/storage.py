from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from roadscan.models import ScanResult


class ScanHistory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS scans (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, vin TEXT, payload TEXT NOT NULL)"
            )

    def save(self, result: ScanResult) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO scans (started_at, vin, payload) VALUES (?, ?, ?)",
                (result.started_at.isoformat(), result.vin, json.dumps(result.as_dict())),
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)
