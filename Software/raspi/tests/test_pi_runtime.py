from __future__ import annotations

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.pi.registry import (
    clear_registry_for_tests,
    register_variable,
    get_registry,
)
from datalogger.pi.runtime import LoggingRuntime, RealtimeRuntime


def setup_function(function):
    clear_registry_for_tests()


def _register_variable(identifier: str, numeric_id: int, rate_hz: int, *, value: int = 1):
    register_variable(
        identifier=identifier,
        numeric_id=numeric_id,
        storage_bytes=2,
        rate_hz=rate_hz,
        read=lambda value=value: value,
        source_device="pi",
        path=f"path.{identifier}",
    )


def test_logging_runtime_tick_grouping():
    _register_variable("pi.var1", 1, 100, value=10)
    _register_variable("pi.var2", 2, 50, value=20)
    config = LogConfiguration(
        base_name="demo",
        channels=[
            ChannelDefinition(1, "pi.var1", 100, 2, 1.0, 0.0, device="pi"),
            ChannelDefinition(2, "pi.var2", 50, 2, 1.0, 0.0, device="pi"),
        ],
    )
    runtime = LoggingRuntime(config, time_provider=lambda: 123456789)
    frames = runtime.tick(10)
    assert len(frames) == 1
    assert frames[0].channel_data[0][1] == 10
    frames = runtime.tick(10)
    assert len(frames) == 2
    rates = [sorted((ch.definition.rate_hz for ch, _ in frame.channel_data)) for frame in frames]
    assert rates[0] == [100]
    assert rates[1] == [50]


def test_realtime_runtime_snapshot():
    _register_variable("pi.rt", 10, 5, value=42)
    descriptor = get_registry().resolve(10).descriptor
    runtime = RealtimeRuntime([descriptor])
    snapshot = runtime.snapshot()
    assert snapshot["pi.rt"] == 42


