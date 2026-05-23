from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BootloaderSimulator:
    boot_mode: bool = False
    flash_session_active: bool = False
    last_operation: str = ""
    last_error: str = ""

    def enter(self) -> None:
        self.boot_mode = True
        self.last_operation = "enter_bootloader"

    def exit(self) -> None:
        self.boot_mode = False
        self.flash_session_active = False
        self.last_operation = "exit_bootloader"

    def get_info(self) -> dict:
        return {
            "boot_mode": self.boot_mode,
            "flash_session_active": self.flash_session_active,
            "last_operation": self.last_operation,
            "last_error": self.last_error,
            "service_stub": True,
        }

    def flash_begin(self) -> dict:
        self.flash_session_active = True
        self.last_operation = "boot_flash_begin"
        return {"accepted": True, "stub": True}

    def flash_write_chunk(self) -> dict:
        self.last_operation = "boot_flash_write_chunk"
        return {"accepted": True, "stub": True}

    def flash_verify(self) -> dict:
        self.last_operation = "boot_flash_verify"
        return {"verified": True, "stub": True}

    def reboot_to_app(self) -> dict:
        self.boot_mode = False
        self.flash_session_active = False
        self.last_operation = "boot_reboot_to_app"
        return {"rebooting_to_app": True, "stub": True}
