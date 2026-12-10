"""Independent XCP UDP client for the continuous host profile."""
import socket
from struct import pack, unpack_from
from threading import Event, Thread


class ContinuousDaq:
    def __init__(self, port, event):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.connect(("127.0.0.1", port))
        self.socket.settimeout(2)
        try:
            for counter, command in enumerate((
                b"\xff\x00", b"\xd6", pack("<BBH", 0xd5, 0, 1),
                pack("<BBHB", 0xd4, 0, 0, 1), pack("<BBHBB", 0xd3, 0, 0, 0, 1),
                pack("<BBHBB", 0xe2, 0, 0, 0, 0),
                pack("<BBBBI", 0xe1, 0xff, 8, 0x80, 2),
                pack("<BBHHBB", 0xe0, 0x10, 0, event, 1, 0),
                pack("<BBH", 0xde, 2, 0), b"\xdd\x01"
            )):
                self.socket.send(pack("<HH", len(command), counter) + command)
                if self.socket.recv(4096)[4] != 0xff:
                    raise RuntimeError(f"XCP rejected DAQ setup command {command[0]:#x}")
        except BaseException:
            self.socket.close()
            raise
        self.socket.settimeout(.2)
        self.finished = Event()
        self.values = []
        self.failure = None
        self.worker = Thread(target=self._receive, name="independent-daq-client")
        self.worker.start()

    def _receive(self):
        try:
            while True:
                try:
                    data = self.socket.recv(4096)
                except socket.timeout:
                    if self.finished.is_set():
                        return
                    continue
                while data:
                    size, _ = unpack_from("<HH", data)
                    dto = data[4:4 + size]
                    if len(dto) != size or size != 16 or dto[0] != 0:
                        raise ValueError(f"unexpected DAQ DTO length or PID: {size}")
                    self.values.append(dto[-8:])
                    data = data[4 + size:]
        except (ValueError, OSError) as exc:
            self.failure = exc

    def close(self):
        self.finished.set()
        self.worker.join()
        self.socket.close()
        if self.failure:
            raise self.failure
