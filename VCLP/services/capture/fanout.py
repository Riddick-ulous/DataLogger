"""Independent bounded observation queues for host subscribers."""
from queue import Full, Queue


class ObservationFanout:
    def __init__(self, depths):
        self._queues = {name: Queue(depth) for name, depth in depths.items() if depth > 0}
        if len(self._queues) != len(depths):
            raise ValueError("subscriber depth must be positive")
        self.drops = dict.fromkeys(self._queues, 0)

    def publish(self, boot, observations):
        batch = boot, tuple(observations)
        if not batch[1]:
            return
        for name, queue in self._queues.items():
            try:
                queue.put_nowait(batch)
            except Full:
                self.drops[name] += 1

    def take(self, name):
        return self._queues[name].get_nowait()
