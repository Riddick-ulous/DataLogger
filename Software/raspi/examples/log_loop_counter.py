"""Example script: run a 100 Hz loop and log the loop counter."""

from __future__ import annotations

import time
from pathlib import Path

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable
from datalogger.pi import LoopManager, get_registry, register_variable_name
from datalogger.pi.runtime import LoggingRuntime
from datalogger.storage.log_writer import BinaryLogWriter

loop_counter = 0


def setup_userspace(loop_manager: LoopManager) -> None:
    loop_manager.register("userspace.loop_100hz", 10, loop_100hz)


def loop_100hz() -> None:
    global loop_counter
    loop_counter = (loop_counter + 1) & 0xFFFFFFFF


def build_configuration() -> tuple[LogConfiguration, MetadataTable]:
    registry = get_registry()
    descriptor = registry.resolve("pi.userspace.loop_counter").descriptor
    config = LogConfiguration(
        base_name="loop_counter_demo",
        channels=[
            ChannelDefinition(
                channel_id=descriptor.numeric_id,
                name=descriptor.identifier,
                rate_hz=100,
                dlc_bytes=descriptor.storage_bytes,
                gain=descriptor.gain,
                offset=descriptor.offset,
            )
        ],
    )
    table = MetadataTable([descriptor], version="demo")
    return config, table


def main() -> None:
    register_variable_name(
        "loop_counter",
        identifier="pi.userspace.loop_counter",
        description="Userspace loop counter",
    )

    loop_manager = LoopManager()
    setup_userspace(loop_manager)

    config, table = build_configuration()
    runtime = LoggingRuntime(config)

    logs_dir = Path("logs")
    logs_dir.mkdir(parents=True, exist_ok=True)

    with BinaryLogWriter(table, logs_dir, "loop_counter") as writer:
        last_tick_ns = time.monotonic_ns()
        end_time = time.monotonic() + 2.0  # log for 2 seconds

        while time.monotonic() < end_time:
            loop_manager.run_pending()

            now_ns = time.monotonic_ns()
            delta_ms = max(0, (now_ns - last_tick_ns) // 1_000_000)
            last_tick_ns = now_ns

            frames = runtime.tick(delta_ms)
            for frame in frames:
                payload = bytearray()
                for channel, value in frame.channel_data:
                    payload.extend(int(value).to_bytes(channel.definition.dlc_bytes, "little", signed=False))
                writer.write_frame(bytes(payload), frame.timestamp_ns)

            time.sleep(0.001)

        print("Log file written to:", writer.current_path)


if __name__ == "__main__":
    main()
