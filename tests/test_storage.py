from pathlib import Path

from roadscan.demo import demo_transport
from roadscan.service import DiagnosticService
from roadscan.storage import ScanHistory


def test_history_lists_and_exports_scans(tmp_path: Path) -> None:
    transport = demo_transport()
    with transport:
        result = DiagnosticService(transport).scan()
    history = ScanHistory(tmp_path / "history.db")
    history.save(result)

    records = history.list()
    assert len(records) == 1
    assert records[0]["vin"] == "1HGCM82633A004352"
    assert records[0]["trouble_codes"][0]["code"] == "P0133"

    output = tmp_path / "scans.csv"
    assert history.export_csv(output, records) == 1
    assert "P0133" in output.read_text(encoding="utf-8")
    assert "live_values" in output.read_text(encoding="utf-8")

    json_output = tmp_path / "scans.json"
    assert history.export_json(json_output) == 1
    assert "1HGCM82633A004352" in json_output.read_text(encoding="utf-8")
