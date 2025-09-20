from pathlib import Path

import json

from datalogger.tools import pi_metadata_export


def test_pi_metadata_export_cli(tmp_path: Path) -> None:
    json_path = tmp_path / "pi.json"
    log_path = tmp_path / "pi_logconfig.csv"
    exit_code = pi_metadata_export.main([
        "--output",
        str(json_path),
        "--logconfig",
        str(log_path),
        "--base-name",
        "pi_demo",
        "--version",
        "test-version",
    ])
    assert exit_code == 0
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["version"] == "test-version"
    assert data["device"]["role"] == "pi"
    assert any(var["identifier"] == "pi.cpu_load" for var in data["variables"])
    assert log_path.exists()
    csv_text = log_path.read_text(encoding="utf-8")
    assert "pi.cpu_load" in csv_text
