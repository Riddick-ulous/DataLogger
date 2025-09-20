from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable


def _build_metadata() -> MetadataTable:
    config = LogConfiguration(
        base_name="demo",
        channels=[
            ChannelDefinition(1, "a", 100, 4, 1.0, 0.0, device="stm", address="0x1000", path="stm.loop_usage"),
            ChannelDefinition(2, "b", 10, 2, 0.5, 1.0, device="pi", address="0x2000", path="pi.sensor"),
        ],
    )
    return MetadataTable.from_log_configuration(config, device_id="stm", device_role="mcu")


def test_metadata_crc_consistency() -> None:
    table = _build_metadata()
    crc_first = table.crc32()
    crc_second = table.crc32()
    assert crc_first == crc_second
    payload = table.to_json_dict()
    assert payload["crc32"] == crc_first


def test_metadata_json_structure() -> None:
    table = _build_metadata()
    payload = table.to_json_dict()
    assert payload["version"] == "0.1.0"
    assert "generated_at" in payload
    device = payload.get("device", {})
    assert device.get("id") == "stm"
    variables = payload["variables"]
    assert len(variables) == 2

    first = variables[0]
    assert first["identifier"] == "stm.ch1"
    assert first["numeric_id"] == 1
    assert first["type_hint"] == "uint32"
    assert first["storage_bytes"] == 4
    assert first["rate_hz"] == 100
    assert first["gain"] == 1.0
    assert first["offset"] == 0.0
    assert first.get("writable", False) is False
    assert first.get("unit") is None
    assert first["source_device"] == "stm"
    assert first["address"] == "0x1000"
    assert first["path"] == "stm.loop_usage"

    second = variables[1]
    assert second["identifier"] == "pi.ch2"
    assert second["source_device"] == "pi"
    assert second["type_hint"] == "uint16"
