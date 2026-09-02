from __future__ import annotations

import json
import os
import sqlite3
import tempfile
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

    def list(self, limit: int | None = 50) -> list[dict[str, Any]]:
        if limit is not None and limit < 1:
            raise ValueError("History limit must be positive")
        with self._connect() as connection:
            query = "SELECT id, started_at, vin, payload FROM scans ORDER BY id DESC"
            rows = (
                connection.execute(f"{query} LIMIT ?", (limit,)).fetchall()
                if limit is not None
                else connection.execute(query).fetchall()
            )
        records = []
        for identifier, started_at, vin, payload in rows:
            record = json.loads(payload)
            record.update({"id": identifier, "started_at": started_at, "vin": vin})
            records.append(record)
        return records

    def export_csv(self, path: Path, records: Iterable[dict[str, Any]] | None = None) -> int:
        import csv

        exported = list(records) if records is not None else self.list(limit=None)
        temporary_path: Path | None = None
        replaced = False
        try:
            with tempfile.NamedTemporaryFile(
                "w", newline="", encoding="utf-8", dir=path.parent, delete=False
            ) as handle:
                temporary_path = Path(handle.name)
                writer = csv.DictWriter(
                    handle,
                    fieldnames=(
                        "id",
                        "started_at",
                        "vin",
                        "adapter_name",
                        "supported_pids",
                        "readiness",
                        "live_values",
                        "trouble_codes",
                        "warnings",
                    ),
                )
                writer.writeheader()
                for record in exported:
                    writer.writerow(
                        {
                            "id": record.get("id"),
                            "started_at": record.get("started_at"),
                            "vin": record.get("vin"),
                            "adapter_name": record.get("adapter_name"),
                            "supported_pids": json.dumps(record.get("supported_pids", [])),
                            "readiness": json.dumps(record.get("readiness")),
                            "live_values": json.dumps(record.get("live_values", [])),
                            "trouble_codes": json.dumps(record.get("trouble_codes", [])),
                            "warnings": json.dumps(record.get("warnings", [])),
                        }
                    )
            os.replace(temporary_path, path)
            replaced = True
        finally:
            if temporary_path is not None and not replaced:
                temporary_path.unlink(missing_ok=True)
        return len(exported)

    def export_json(self, path: Path, records: Iterable[dict[str, Any]] | None = None) -> int:
        exported = list(records) if records is not None else self.list(limit=None)
        temporary_path: Path | None = None
        replaced = False
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=path.parent, delete=False
            ) as handle:
                temporary_path = Path(handle.name)
                json.dump(exported, handle, indent=2)
                handle.write("\n")
            os.replace(temporary_path, path)
            replaced = True
        finally:
            if temporary_path is not None and not replaced:
                temporary_path.unlink(missing_ok=True)
        return len(exported)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)
