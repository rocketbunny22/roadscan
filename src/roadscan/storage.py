from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from roadscan.models import ScanResult

DEFAULT_HISTORY_PATH = Path.home() / ".local/share/roadscan/scans.db"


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

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("History limit must be positive")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, started_at, vin, payload FROM scans ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        records = []
        for identifier, started_at, vin, payload in rows:
            record = json.loads(payload)
            record.update({"id": identifier, "started_at": started_at, "vin": vin})
            records.append(record)
        return records

    def export_csv(self, path: Path, records: Iterable[dict[str, Any]] | None = None) -> int:
        import csv

        exported = list(records) if records is not None else self.list(limit=10_000)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=("id", "started_at", "vin", "adapter_name", "trouble_codes", "warnings"),
            )
            writer.writeheader()
            for record in exported:
                writer.writerow(
                    {
                        "id": record.get("id"),
                        "started_at": record.get("started_at"),
                        "vin": record.get("vin"),
                        "adapter_name": record.get("adapter_name"),
                        "trouble_codes": "; ".join(
                            dtc["code"] for dtc in record.get("trouble_codes", [])
                        ),
                        "warnings": "; ".join(record.get("warnings", [])),
                    }
                )
        return len(exported)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)
