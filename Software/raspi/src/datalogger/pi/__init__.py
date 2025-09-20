"""Raspberry Pi variable registry."""

from .registry import iter_variables, PI_METADATA_VERSION, PI_DEVICE_ID, PI_DEVICE_ROLE

__all__ = [
    "iter_variables",
    "PI_METADATA_VERSION",
    "PI_DEVICE_ID",
    "PI_DEVICE_ROLE",
]
