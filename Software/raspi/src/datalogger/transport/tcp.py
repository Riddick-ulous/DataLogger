from __future__ import annotations

import socket
from dataclasses import dataclass
from typing import Optional


@dataclass
class TcpSettings:
    host: str = "127.0.0.1"
    port: int = 39400
    timeout: float = 1.0


class TcpCommandClient:
    def __init__(self, settings: TcpSettings | None = None) -> None:
        self.settings = settings or TcpSettings()
        self._socket: Optional[socket.socket] = None

    def connect(self) -> None:
        if self._socket is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.settings.timeout)
        sock.connect((self.settings.host, self.settings.port))
        self._socket = sock

    def close(self) -> None:
        if self._socket:
            self._socket.close()
            self._socket = None

    def send_json(self, payload: dict) -> None:
        import json

        if self._socket is None:
            raise RuntimeError("TCP client not connected")
        data = json.dumps(payload).encode("utf-8") + b"\n"
        self._socket.sendall(data)
