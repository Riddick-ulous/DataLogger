"""Raspberry Pi variable registry."""

from .registry import (
    PI_DEVICE_ID,
    PI_DEVICE_ROLE,
    PI_METADATA_VERSION,
    clear_registry_for_tests,
    get_registry,
    iter_runtime_variables,
    iter_variables,
    register_variable,
    register_variable_ref,
    register_variable_name,
    unregister_variable,
)
from .loop_timer import LoopManager, LoopTimer, LoopTimerMetrics
from .userspace import (
    UserSpace,
    initialize_default_userspace,
    reset_default_userspace_for_tests,
)

__all__ = [
    "PI_DEVICE_ID",
    "PI_DEVICE_ROLE",
    "PI_METADATA_VERSION",
    "clear_registry_for_tests",
    "get_registry",
    "iter_runtime_variables",
    "iter_variables",
    "register_variable",
    "register_variable_ref",
    "register_variable_name",
    "unregister_variable",
    "LoopManager",
    "LoopTimer",
    "LoopTimerMetrics",
    "UserSpace",
    "initialize_default_userspace",
    "reset_default_userspace_for_tests",
]


