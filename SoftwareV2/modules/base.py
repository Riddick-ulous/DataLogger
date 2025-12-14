from dataclasses import dataclass
from typing import Dict

@dataclass(frozen=True)
class Parameter:
    id: int
    name: str
    type: str
    unit: str
    producer_loop: str
    max_log_rate_hz: int
    category: str
    writable: bool = False
    loggable: bool = True
    producer_source: str = "host"
    default: float = 0.0

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "unit": self.unit,
            "producer_loop": self.producer_loop,
            "producer_source": self.producer_source,
            "max_log_rate_hz": self.max_log_rate_hz,
            "writable": self.writable,
            "loggable": self.loggable,
            "category": self.category,
            "default": self.default,
        }
