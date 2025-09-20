from pathlib import Path

import json
import pytest

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable
from datalogger.tools import metadata_merge


def _write_metadata(tmp_path: Path, name: str, channels: list[ChannelDefinition]) -> Path:
    table = MetadataTable.from_log_configuration(
        LogConfiguration(base_name=name, channels=channels),
        device_id=name,
    )
    path = tmp_path / f"{name}.json"
    table.to_json_file(path)
    return path


def test_metadata_merge_creates_output(tmp_path: Path) -> None:
    stm_path = _write_metadata(
        tmp_path,
        "stm",
        [
            ChannelDefinition(1, "loop", 100, 4, 1.0, 0.0, device="stm", address="0x1000"),
        ],
    )
    pi_path = _write_metadata(
        tmp_path,
        "pi",
        [
            ChannelDefinition(10, "cpu", 10, 2, 1.0, 0.0, device="pi", address="0x2000"),
        ],
    )

    output = tmp_path / "merged.json"
    logconfig = tmp_path / "logconfig.csv"
    exit_code = metadata_merge.main([
        "merge",
        str(stm_path),
        str(pi_path),
        "--output",
        str(output),
        "--logconfig",
        str(logconfig),
        "--base-name",
        "project",
        "--conflict",
        "error",
    ])
    assert exit_code == 0
    data = json.loads(output.read_text(encoding="utf-8"))
    identifiers = {var["identifier"] for var in data["variables"]}
    assert "stm.ch1" in identifiers
    assert "pi.ch10" in identifiers
    assert logconfig.exists()
    csv_content = logconfig.read_text(encoding="utf-8")
    assert "stm" in csv_content
    assert "pi" in csv_content


def test_metadata_merge_duplicate_error(tmp_path: Path) -> None:
    channel = ChannelDefinition(1, "loop", 100, 4, 1.0, 0.0, device="stm")
    left = _write_metadata(tmp_path, "left", [channel])
    right = _write_metadata(tmp_path, "right", [channel])

    with pytest.raises(ValueError):
        metadata_merge.main([
            "merge",
            str(left),
            str(right),
            "--output",
            str(tmp_path / "merged.json"),
        ])
