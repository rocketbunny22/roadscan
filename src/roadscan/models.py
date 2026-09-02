from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class DiagnosticTroubleCode:
    code: str
    status: str
    description: str


@dataclass(frozen=True)
class LiveValue:
    key: str
    label: str
    value: float | int | str
    unit: str | None = None


@dataclass
class ScanResult:
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    adapter_name: str = "Unknown adapter"
    vin: str | None = None
    supported_pids: set[int] = field(default_factory=set)
    live_values: list[LiveValue] = field(default_factory=list)
    trouble_codes: list[DiagnosticTroubleCode] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["started_at"] = self.started_at.isoformat()
        data["supported_pids"] = sorted(self.supported_pids)
        return data
