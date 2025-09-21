from __future__ import annotations

import json
from pathlib import Path

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable, VariableDescriptor
from datalogger.pi.registry import RuntimeRegistry, RuntimeVariable
from datalogger.pi.runtime import LoggingRuntime
from datalogger.storage.log_format import iter_frames, parse_header
from datalogger.storage.log_writer import BinaryLogWriter


def _sequence_reader(values: list[int]):
    iterator = iter(values)
    last = values[-1]

    def reader() -> int:
        nonlocal last
        try:
            last = next(iterator)
        except StopIteration:
            pass
        return last

    return reader


def _register_sequence(registry: RuntimeRegistry, descriptor: VariableDescriptor, values: list[int]) -> None:
    registry.register(
        RuntimeVariable(
            descriptor=descriptor,
            read=_sequence_reader(values),
        ),
        replace=True,
    )


def test_logging_pipeline_end_to_end(tmp_path: Path) -> None:
    registry = RuntimeRegistry()
    descriptor_a = VariableDescriptor(
        identifier="pi.integration.var_a",
        numeric_id=0x6000,
        type_hint="uint16",
        storage_bytes=2,
        rate_hz=10,
        gain=1.0,
        offset=0.0,
        writable=False,
        unit=None,
        source_device="raspberry-pi",
        path="raspberry-pi.integration.var_a",
    )
    descriptor_b = VariableDescriptor(
        identifier="pi.integration.var_b",
        numeric_id=0x6001,
        type_hint="uint16",
        storage_bytes=2,
        rate_hz=10,
        gain=1.0,
        offset=0.0,
        writable=False,
        unit=None,
        source_device="raspberry-pi",
        path="raspberry-pi.integration.var_b",
    )

    var_a_values = [100, 101, 102]
    var_b_values = [50, 60, 70]
    _register_sequence(registry, descriptor_a, var_a_values)
    _register_sequence(registry, descriptor_b, var_b_values)

    config = LogConfiguration(
        base_name="integration",
        channels=[
            ChannelDefinition(0x6000, "pi.integration.var_a", 10, 2, 1.0, 0.0, device="raspberry-pi"),
            ChannelDefinition(0x6001, "pi.integration.var_b", 10, 2, 1.0, 0.0, device="raspberry-pi"),
        ],
    )
    logconfig_path = tmp_path / "logconfig.csv"
    config.to_csv(logconfig_path)
    assert logconfig_path.exists()

    metadata = MetadataTable.from_log_configuration(config, device_id="raspberry-pi", device_role="pi")
    metadata_path = tmp_path / "metadata.json"
    metadata.to_json_file(metadata_path)
    metadata_payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    identifiers = [entry["identifier"] for entry in metadata_payload["variables"]]
    assert identifiers == ["raspberry-pi.ch24576", "raspberry-pi.ch24577"]

    runtime = LoggingRuntime(config, registry=registry)
    logs_dir = tmp_path / "logs"
    expected_frames: list[list[int]] = []
    with BinaryLogWriter(metadata, logs_dir, "integration") as writer:
        log_path = writer.current_path
        for _ in range(len(var_a_values)):
            frames = runtime.tick(100)
            assert len(frames) == 1
            frame = frames[0]
            frame_values = [int(value) for _, value in frame.channel_data]
            expected_frames.append(frame_values)
            payload = bytearray()
            for channel, value in frame.channel_data:
                payload.extend(int(value).to_bytes(channel.definition.dlc_bytes, "little", signed=False))
            writer.write_frame(bytes(payload), frame.timestamp_ns)
    assert log_path is not None

    log_bytes = log_path.read_bytes()
    descriptors, info, offset = parse_header(log_bytes)
    assert info["var_count"] == 2
    decoded_frames: list[list[int]] = []
    for _, _, payload, _crc in iter_frames(log_bytes, offset):
        cursor = 0
        values: list[int] = []
        for descriptor in descriptors:
            raw = int.from_bytes(payload[cursor:cursor + descriptor.storage_bytes], "little")
            cursor += descriptor.storage_bytes
            scaled = int(raw * descriptor.gain + descriptor.offset)
            values.append(scaled)
        decoded_frames.append(values)

    assert decoded_frames == expected_frames
