from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import VariableDescriptor
from datalogger.pi.registry import RuntimeRegistry, RuntimeVariable, get_registry

TimeProvider = Callable[[], int]


@dataclass
class ActiveChannel:
    definition: ChannelDefinition
    runtime_variable: RuntimeVariable

    def sample(self) -> int:
        raw = self.runtime_variable.read()
        value = raw * self.definition.gain + self.definition.offset
        return int(value)

    @property
    def numeric_id(self) -> int:
        return self.runtime_variable.numeric_id

    @property
    def identifier(self) -> str:
        return self.runtime_variable.identifier


@dataclass
class LoggingFrame:
    timestamp_ns: int
    channel_data: List[Tuple[ActiveChannel, int]]


class RateGroup:
    def __init__(self, period_ms: int, channels: List[ActiveChannel]):
        self.period_ms = max(1, period_ms)
        self.channels = channels
        self._accumulator = 0

    def advance(self, delta_ms: int, time_provider: TimeProvider) -> List[LoggingFrame]:
        self._accumulator += delta_ms
        frames: List[LoggingFrame] = []
        while self._accumulator >= self.period_ms:
            self._accumulator -= self.period_ms
            timestamp = time_provider()
            channel_data = [(channel, channel.sample()) for channel in self.channels]
            frames.append(LoggingFrame(timestamp_ns=timestamp, channel_data=channel_data))
        return frames


class LoggingRuntime:
    def __init__(
        self,
        configuration: LogConfiguration,
        *,
        registry: Optional[RuntimeRegistry] = None,
        time_provider: Optional[TimeProvider] = None,
    ) -> None:
        self.registry = registry or get_registry()
        self.time_provider = time_provider or time.monotonic_ns
        self.groups: List[RateGroup] = []
        self.channels: List[ActiveChannel] = []
        self._build(configuration)

    def _build(self, configuration: LogConfiguration) -> None:
        grouped: Dict[int, List[ActiveChannel]] = {}
        for channel_def in configuration.channels:
            variable = self._resolve_channel(channel_def)
            active = ActiveChannel(definition=channel_def, runtime_variable=variable)
            self.channels.append(active)
            period_ms = _period_for_rate(channel_def.rate_hz)
            grouped.setdefault(period_ms, []).append(active)
        self.groups = [RateGroup(period, chans) for period, chans in sorted(grouped.items())]

    def _resolve_channel(self, channel_def: ChannelDefinition) -> RuntimeVariable:
        identifier = channel_def.name if channel_def.name else f"ch{channel_def.channel_id}"
        try:
            return self.registry.resolve(channel_def.channel_id)
        except KeyError:
            try:
                return self.registry.resolve(identifier)
            except KeyError as exc:
                raise KeyError(
                    f"no runtime variable registered for channel id {channel_def.channel_id}"
                ) from exc

    def tick(self, delta_ms: int) -> List[LoggingFrame]:
        frames: List[LoggingFrame] = []
        for group in self.groups:
            frames.extend(group.advance(delta_ms, self.time_provider))
        return frames

    def collect_once(self) -> LoggingFrame:
        timestamp = self.time_provider()
        data = [(channel, channel.sample()) for channel in self.channels]
        return LoggingFrame(timestamp_ns=timestamp, channel_data=data)


class RealtimeRuntime:
    def __init__(
        self,
        descriptors: Iterable[VariableDescriptor],
        *,
        registry: Optional[RuntimeRegistry] = None,
    ) -> None:
        self.registry = registry or get_registry()
        self.channels: List[ActiveChannel] = []
        for descriptor in descriptors:
            variable = self.registry.resolve(descriptor.numeric_id)
            channel_def = ChannelDefinition(
                channel_id=descriptor.numeric_id,
                name=descriptor.identifier,
                rate_hz=max(descriptor.rate_hz, 1),
                dlc_bytes=descriptor.storage_bytes,
                gain=descriptor.gain,
                offset=descriptor.offset,
            )
            self.channels.append(ActiveChannel(channel_def, variable))

    def snapshot(self) -> Dict[str, int]:
        return {channel.identifier: channel.sample() for channel in self.channels}


def _period_for_rate(rate_hz: int) -> int:
    if rate_hz <= 0:
        return 1000
    period = int(round(1000 / rate_hz))
    return max(1, period)
