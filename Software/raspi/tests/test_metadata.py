from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable


def test_metadata_crc_consistency() -> None:
    config = LogConfiguration(
        base_name="demo",
        channels=[
            ChannelDefinition(1, "a", 100, 4, 1.0, 0.0),
            ChannelDefinition(2, "b", 10, 2, 0.5, 1.0),
        ],
    )
    table = MetadataTable.from_log_configuration(config)
    crc_first = table.crc32()
    crc_second = table.crc32()
    assert crc_first == crc_second
    payload = table.to_json_dict()
    assert payload["crc32"] == crc_first
