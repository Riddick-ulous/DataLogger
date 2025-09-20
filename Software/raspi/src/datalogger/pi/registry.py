"""Raspberry Pi variable registry and runtime mapping."""

from __future__ import annotations

import inspect
import threading
from dataclasses import dataclass
from itertools import count
from typing import Any, Callable, Dict, Iterable, Iterator, Optional

from datalogger.metadata import VariableDescriptor

PI_METADATA_VERSION = "0.1.0"
PI_DEVICE_ID = "raspberry-pi"
PI_DEVICE_ROLE = "pi"

ReadCallable = Callable[[], int]
WriteCallable = Callable[[int], None]
TransformCallable = Callable[[int], int]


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
        self._id_counter = count(start=0x5000)

    def _generate_numeric_id(self) -> int:
        with self._lock:
            while True:
                candidate = next(self._id_counter)
                if candidate not in self._by_numeric_id:
                    return candidate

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
            self._id_counter = count(start=0x5000)


_registry = RuntimeRegistry()


def get_registry() -> RuntimeRegistry:
    return _registry


def register_variable(
    *,
    identifier: str,
    numeric_id: Optional[int] = None,
    storage_bytes: Optional[int] = None,
    rate_hz: Optional[int] = None,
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
) -> RuntimeVariable:
    registry = get_registry()
    resolved_id = numeric_id if numeric_id is not None else registry._generate_numeric_id()
    storage = storage_bytes if storage_bytes is not None else 4
    rate_value = rate_hz if rate_hz is not None else 0

    descriptor = VariableDescriptor(
        identifier=identifier,
        numeric_id=resolved_id,
        type_hint=_type_hint_for_size(storage),
        storage_bytes=storage,
        rate_hz=rate_value,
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
    registry.register(variable, replace=replace)
    return variable


def register_variable_ref(
    obj,
    attr: str,
    *,
    identifier: str,
    numeric_id: Optional[int] = None,
    storage_bytes: Optional[int] = None,
    rate_hz: Optional[int] = None,
    gain: float = 1.0,
    offset: float = 0.0,
    writable: bool = False,
    unit: Optional[str] = None,
    source_device: Optional[str] = PI_DEVICE_ID,
    address: Optional[str] = None,
    path: Optional[str] = None,
    category: Optional[str] = None,
    description: Optional[str] = None,
    read_transform: Optional[TransformCallable] = None,
    write_transform: Optional[TransformCallable] = None,
    replace: bool = False,
) -> RuntimeVariable:
    def _raw_value() -> int:
        if hasattr(obj, attr):
            value = getattr(obj, attr)
        else:
            try:
                value = obj[attr]  # type: ignore[index]
            except (TypeError, KeyError) as exc:
                raise AttributeError(
                    f"object {obj!r} has no attribute or key '{attr}'"
                ) from exc
        return value

    initial_value = _raw_value()
    if read_transform is not None:
        sample_value = read_transform(int(initial_value))
    else:
        sample_value = int(initial_value)

    inferred_storage = storage_bytes if storage_bytes is not None else _infer_storage_bytes(sample_value)

    def _resolve_value() -> int:
        value = _raw_value()
        if read_transform is not None:
            value = read_transform(int(value))
        return int(value)

    write_callable: Optional[WriteCallable] = None
    if writable or write_transform is not None:
        def _store_value(raw_value: int) -> None:
            value_to_store = write_transform(raw_value) if write_transform else raw_value
            if hasattr(obj, attr):
                setattr(obj, attr, value_to_store)
            else:
                obj[attr] = value_to_store  # type: ignore[index]
        write_callable = _store_value

    derived_path = path
    if derived_path is None:
        prefix = source_device or "pi"
        derived_path = f"{prefix}.{attr}"

    return register_variable(
        identifier=identifier,
        numeric_id=numeric_id,
        storage_bytes=inferred_storage,
        rate_hz=rate_hz,
        gain=gain,
        offset=offset,
        writable=writable or write_callable is not None,
        unit=unit,
        source_device=source_device,
        address=address,
        path=derived_path,
        category=category,
        description=description,
        read=_resolve_value,
        write=write_callable,
        replace=replace,
    )


def register_variable_name(
    name: str,
    *,
    identifier: Optional[str] = None,
    namespace: Optional[Dict[str, Any]] = None,
    prefix: Optional[str] = None,
    **kwargs,
) -> RuntimeVariable:
    """Convenience helper that registers a variable by Name.

    Looks up *name* in the caller's globals (or the provided ``namespace``),
    and forwards the registration to :func:`register_variable_ref`.
    """

    frame = inspect.currentframe()
    try:
        caller = frame.f_back if frame is not None else None
        ns = namespace or (caller.f_globals if caller is not None else globals())
    finally:
        del frame

    if name not in ns:
        raise AttributeError(f"name '{name}' not found in namespace")

    resolved_identifier = identifier or f"{prefix or 'pi'}.{name}"
    if "path" not in kwargs or kwargs["path"] is None:
        kwargs["path"] = f"{prefix or 'pi'}.{name}"

    return register_variable_ref(
        ns,
        name,
        identifier=resolved_identifier,
        **kwargs,
    )


def unregister_variable(identifier: str) -> None:
    get_registry().unregister(identifier)


def iter_variables() -> Iterable[VariableDescriptor]:
    return list(get_registry().iter_descriptors())


def iter_runtime_variables() -> Iterable[RuntimeVariable]:
    return list(get_registry().iter_variables())


def clear_registry_for_tests() -> None:
    get_registry().clear()


def _type_hint_for_size(size: int) -> str:
    return {1: "uint8", 2: "uint16", 4: "uint32", 8: "uint64"}.get(size, f"byte[{size}]")


def _infer_storage_bytes(value: int) -> int:
    if isinstance(value, bool):
        return 1
    if isinstance(value, int):
        if -128 <= value <= 127:
            return 1
        if -32768 <= value <= 32767:
            return 2
        if -2147483648 <= value <= 2147483647:
            return 4
        return 8
    raise TypeError(
        "Unable to infer storage size for value; specify storage_bytes explicitly."
    )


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





