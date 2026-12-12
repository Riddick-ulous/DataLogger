"""Framework-independent view state for a connected Engineering workspace."""
from dataclasses import dataclass

from engineering.network.client import RemoteError


@dataclass(frozen=True)
class ConnectionView:
    device: dict
    connected: bool
    operating: str | None
    health: dict
    error_code: str | None = None

    @classmethod
    def refresh(cls, client, device):
        try:
            status = client.call("system-status")
        except RemoteError as error:
            connected = error.code not in {"STALE_SESSION", "ACCESS_DENIED"}
            return cls(device.copy(), connected, None, {}, error.code)
        except OSError:
            return cls(device.copy(), False, None, {}, "CONNECTION_UNAVAILABLE")
        return cls(device.copy(), True, status["operating"], status["health"].copy())
