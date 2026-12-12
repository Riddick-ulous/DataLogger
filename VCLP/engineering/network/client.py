"""Client for the experimental loopback Engineering adapter."""
import json
import socket

from engineering.findsys.registry import manual_endpoint


class RemoteError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Client:
    def __init__(self, endpoint, timeout=5):
        address = manual_endpoint(*endpoint)
        if address[0] != "127.0.0.1":
            raise ValueError("experimental Engineering client requires IPv4 loopback")
        self.socket = socket.create_connection(address, timeout)
        self.reader = self.socket.makefile("rb")
        self.received_bytes = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.reader.close()
        self.socket.close()

    def call(self, command, **fields):
        self.socket.sendall((json.dumps(dict(command=command, **fields)) + "\n").encode())
        line = self.reader.readline(4 * 1024 * 1024 + 1)
        self.received_bytes += len(line)
        if not line.endswith(b"\n"):
            raise ConnectionError("Engineering response unavailable")
        response = json.loads(line)
        if error := response.get("error"):
            raise RemoteError(error["code"], error["message"])
        return response["result"]

    def hello(self, device, key):
        expected = {name: device[name] for name in ("identity", "boot", "firmware", "generation", "catalog_hash")}
        return self.call("hello", expected=expected, key=key)
