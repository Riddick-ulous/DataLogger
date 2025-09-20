import io
from pathlib import Path

from datalogger.config import LogConfiguration


def test_load_config(tmp_path: Path) -> None:
    content = """session
0,1,2
ch0,ch1,ch2
100,50,10
4,2,1
1.0,1.0,1.0
0,0,0
"""
    path = tmp_path / "logconfig.csv"
    path.write_text(content)
    config = LogConfiguration.from_csv(path)
    assert config.base_name == "session"
    assert len(config.channels) == 3
    assert config.channels[0].name == "ch0"
    assert config.channels[1].dlc_bytes == 2
    assert config.max_payload_bytes(5) > 0
