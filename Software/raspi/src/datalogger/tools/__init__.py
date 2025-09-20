"""Support utilities for desktop and Pi tooling."""

from importlib import import_module

__all__ = [
    "device_listener",
    "metadata_merge",
    "pi_metadata_export",
    "dlg_to_csv",
]


def __getattr__(name: str):
    if name in __all__:
        module = import_module(f".{name}", __name__)
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

