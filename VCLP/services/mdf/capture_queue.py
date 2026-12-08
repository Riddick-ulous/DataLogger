"""Bounded host Capture-to-Writer handoff with explicit rejection accounting.

This reference queue carries immutable producer blocks. It does not claim RT
behavior or implement the target IPC/ABI contract.
"""

from queue import Full, Queue


class CaptureOverflow(RuntimeError):
    def __init__(self, message: str, capacity: int, peak_depth: int,
                 rejected_blocks: int):
        super().__init__(message)
        self.capacity = capacity
        self.peak_depth = peak_depth
        self.rejected_blocks = rejected_blocks


class CaptureQueue:
    def __init__(self, capacity: int):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capture capacity must be positive")
        self._queue = Queue(maxsize=capacity)
        self.peak_depth = 0
        self.rejected_blocks = 0

    @property
    def capacity(self) -> int:
        return self._queue.maxsize

    def submit(self, block) -> None:
        if block is None:
            raise ValueError("None is reserved for shutdown")
        try:
            self._queue.put_nowait(block)
        except Full as error:
            self.rejected_blocks += 1
            raise CaptureOverflow("capture queue full", self.capacity,
                                  self.peak_depth, self.rejected_blocks) from error
        self.peak_depth = max(self.peak_depth, self._queue.qsize())

    def receive(self):
        return self._queue.get()

    def close(self, timeout: float = 0.1) -> None:
        self._queue.put(None, timeout=timeout)
