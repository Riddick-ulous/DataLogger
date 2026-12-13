"""Bounded Boolean trigger rules over valid native publications."""
from dataclasses import dataclass
import re

from services.logging.plan import SECOND_NS
from services.logging.trigger import WINDOW_NS
from services.storage.retention import RetentionRequest


@dataclass
class Rule:
    identity: str
    slot: int
    mode: str
    debounce_ns: int
    holdoff_ns: int
    high_since: int | None = None
    armed: bool = False
    last_trigger: int | None = None
    ordinal: int = 0

    def observe(self, row, now_ns):
        if row.quality & 3 != 1 or row.bits not in (0, 1):
            self.high_since = None
            self.armed = False
            return None
        if not row.bits:
            self.high_since = None
            self.armed = True
            return None
        if self.high_since is None:
            self.high_since = now_ns
        if ((self.mode == 'rising' and not self.armed) or now_ns - self.high_since < self.debounce_ns
                or (self.last_trigger is not None and now_ns - self.last_trigger < self.holdoff_ns)):
            return None
        if self.last_trigger is None or now_ns - self.last_trigger > WINDOW_NS:
            self.ordinal += 1
        self.last_trigger = now_ns
        self.armed = False
        return RetentionRequest('trigger', f'{self.identity}-{self.ordinal}', now_ns, self.identity)


def compile_rules(declaration, catalog, outputs):
    if not isinstance(declaration, list) or len(declaration) > 8:
        raise ValueError('Trigger rule count exceeds host admission')
    rules = {}
    for item in declaration:
        if not isinstance(item, dict) or set(item) != {'id', 'condition', 'mode', 'debounce_ns', 'holdoff_ns'}:
            raise ValueError('Invalid Boolean trigger rule')
        identity, condition, mode = item['id'], item['condition'], item['mode']
        debounce, holdoff = item['debounce_ns'], item['holdoff_ns']
        if (not isinstance(identity, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,24}', identity)
                or identity in rules or not isinstance(condition, str) or condition not in outputs
                or mode not in ('rising', 'level') or type(debounce) is not int or type(holdoff) is not int
                or not 0 <= debounce <= WINDOW_NS or not SECOND_NS <= holdoff <= WINDOW_NS):
            raise ValueError('Trigger rule outside admitted Boolean profile')
        descriptor = catalog.resolve(catalog.handle(condition))
        if descriptor['kind'] != 'signal' or descriptor['type']['kind'] != 'bool':
            raise ValueError('Trigger condition requires a native Boolean Catalog source')
        rules[identity] = Rule(identity, outputs[condition], mode, debounce, holdoff)
    return tuple(rules.values())
