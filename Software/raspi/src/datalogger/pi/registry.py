"""Raspberry Pi variable registry and runtime mapping."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Iterator, Optional

from datalogger.metadata import VariableDescriptor

PI_METADATA_VERSION = "0.1.0"
PI_DEVICE_ID = "raspberry-pi"
PI_DEVICE_ROLE = "pi"

ReadCallable = Callable[[], int]
WriteCallable = Callable[[int], None]


@dataclass(frozen=True)
class RuntimeVariable:
    descriptor: VariableDescriptor
    read: ReadCallable
    write: Optional[WriteCallable] = None

    @property
    def identifier(self) -> str:
        return self.descriptor.identifier

    @property
    def numeric_id(self) -> int:
        return self.descriptor.numeric_id


class RuntimeRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_identifier: Dict[str, RuntimeVariable] = {}
        self._by_numeric_id: Dict[int, RuntimeVariable] = {}

    def register(self, variable: RuntimeVariable, *, replace: bool = False) -> None:
        with self._lock:
            identifier = variable.identifier
            numeric_id = variable.numeric_id
            if not replace and identifier in self._by_identifier:
                raise ValueError(f"variable '{identifier}' is already registered")
            if not replace and numeric_id in self._by_numeric_id:
                raise ValueError(f"numeric id {numeric_id} already registered")
            self._by_identifier[identifier] = variable
            self._by_numeric_id[numeric_id] = variable

    def unregister(self, identifier: str) -> None:
        with self._lock:
            variable = self._by_identifier.pop(identifier, None)
            if variable is not None:
                self._by_numeric_id.pop(variable.numeric_id, None)

    def resolve(self, identifier: str | int) -> RuntimeVariable:
        with self._lock:
            if isinstance(identifier, int):
                try:
                    return self._by_numeric_id[identifier]
                except KeyError as exc:
                    raise KeyError(f"unknown numeric id {identifier}") from exc
            try:
                return self._by_identifier[identifier]
            except KeyError as exc:
                raise KeyError(f"unknown identifier '{identifier}'") from exc

    def iter_variables(self) -> Iterator[RuntimeVariable]:
        with self._lock:
            return iter(list(self._by_identifier.values()))

    def iter_descriptors(self) -> Iterator[VariableDescriptor]:
        for variable in self.iter_variables():
            yield variable.descriptor

    def clear(self) -> None:
        with self._lock:
            self._by_identifier.clear()
            self._by_numeric_id.clear()


_registry = RuntimeRegistry()


def get_registry() -> RuntimeRegistry:
    return _registry


def register_variable(
    *,
    identifier: str,
    numeric_id: int,
    storage_bytes: int,
    rate_hz: int,
    gain: float = 1.0,
    offset: float = 0.0,
    writable: bool = False,
    unit: Optional[str] = None,
    source_device: Optional[str] = PI_DEVICE_ID,
    address: Optional[str] = None,
    path: Optional[str] = None,
    category: Optional[str] = None,
    description: Optional[str] = None,
    read: ReadCallable = lambda: 0,
    write: Optional[WriteCallable] = None,
    replace: bool = False,
) -> None:
    descriptor = VariableDescriptor(
        identifier=identifier,
        numeric_id=numeric_id,
        type_hint=_type_hint_for_size(storage_bytes),
        storage_bytes=storage_bytes,
        rate_hz=rate_hz,
        gain=gain,
        offset=offset,
        writable=writable or write is not None,
        unit=unit,
        source_device=source_device,
        address=address,
        path=path,
        category=category,
        description=description,
    )
    variable = RuntimeVariable(descriptor=descriptor, read=read, write=write)
    _registry.register(variable, replace=replace)


def unregister_variable(identifier: str) -> None:
    _registry.unregister(identifier)


def iter_variables() -> Iterable[VariableDescriptor]:
    return list(_registry.iter_descriptors())


def iter_runtime_variables() -> Iterable[RuntimeVariable]:
    return list(_registry.iter_variables())


def clear_registry_for_tests() -> None:
    _registry.clear()


def _type_hint_for_size(size: int) -> str:
    return {1: "uint8", 2: "uint16", 4: "uint32"}.get(size, f"byte[{size}]")


# ---------------------------------------------------------------------------
# Built-in sample variables (placeholder implementations)
# ---------------------------------------------------------------------------

def _read_constant(value: int) -> ReadCallable:
    def reader() -> int:
        return value
    return reader


register_variable(
    identifier="pi.cpu_load",
    numeric_id=0x1000,
    storage_bytes=2,
    rate_hz=10,
    gain=0.1,
    unit="percent",
    path="pi.cpu.load",
    category="system",
    description="Average CPU utilisation (mocked value).",
    read=_read_constant(123),
)

register_variable(
    identifier="pi.mem_free",
    numeric_id=0x1001,
    storage_bytes=4,
    rate_hz=1,
    unit="bytes",
    path="pi.memory.free",
    category="system",
    description="Free memory (mocked).",
    read=_read_constant(1024 * 1024),
)

register_variable(
    identifier="pi.logging.frames_written",
    numeric_id=0x2000,
    storage_bytes=4,
    rate_hz=1,
    unit="frames",
    path="pi.logging.frames",
    category="logging",
    description="Number of frames written by logger (mocked).",
    read=_read_constant(0),
)
