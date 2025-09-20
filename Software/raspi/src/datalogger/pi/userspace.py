from __future__ import annotations

from typing import Optional

from .loop_timer import LoopManager
from .registry import register_variable_ref

_default_userspace: "UserSpace | None" = None


class UserSpace:
    """Simple userspace example with a 100 Hz loop counter."""

    def __init__(
        self,
        loop_manager: Optional[LoopManager] = None,
        *,
        identifier: str = "pi.userspace.loop_counter",
    ) -> None:
        self.loop_manager = loop_manager or LoopManager()
        self.loop_counter = 0
        register_variable_ref(
            self,
            "loop_counter",
            identifier=identifier,
            description="Userspace 100 Hz loop counter",
            replace=True,
        )
        self.loop_manager.register("userspace.loop_100hz", 10, self._loop)

    def _loop(self) -> None:
        self.loop_counter = (self.loop_counter + 1) & 0xFFFFFFFF

    def tick(self) -> None:
        self.loop_manager.run_pending()


def initialize_default_userspace() -> UserSpace:
    global _default_userspace
    if _default_userspace is None:
        _default_userspace = UserSpace()
    return _default_userspace


def reset_default_userspace_for_tests() -> None:
    global _default_userspace
    _default_userspace = None


__all__ = ["UserSpace", "initialize_default_userspace", "reset_default_userspace_for_tests"]
