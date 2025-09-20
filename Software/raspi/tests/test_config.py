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
stm,stm,pi
0x1000,0x1004,0x2000
stm.loop_usage,stm.exec_time,pi.cpu_load
"""
    path = tmp_path / "logconfig.csv"
    path.write_text(content)
    config = LogConfiguration.from_csv(path)
    assert config.base_name == "session"
    assert len(config.channels) == 3
    first = config.channels[0]
    second = config.channels[1]
    assert first.name == "ch0"
    assert second.dlc_bytes == 2
    assert first.device == "stm"
    assert first.address == "0x1000"
    assert second.path == "stm.exec_time"
    assert config.max_payload_bytes(5) > 0
