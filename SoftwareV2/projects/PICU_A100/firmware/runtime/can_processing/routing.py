from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class CanRoute:
    network: str
    can_id: int
    extended: bool
    fd_format: bool
    enabled: bool = True
    queue: str = "rx0"

    def key(self) -> tuple[str, int, bool, bool]:
        return (self.network, self.can_id, self.extended, self.fd_format)

    def to_dict(self) -> dict[str, Any]:
        return {
            "network": self.network,
            "can_id": self.can_id,
            "extended": self.extended,
            "fd_format": self.fd_format,
            "enabled": self.enabled,
            "queue": self.queue,
        }


@dataclass(frozen=True)
class CanTxRule:
    network: str
    can_id: int
    extended: bool
    fd_format: bool
    enabled: bool = True

    def key(self) -> tuple[str, int, bool, bool]:
        return (self.network, self.can_id, self.extended, self.fd_format)

    def to_dict(self) -> dict[str, Any]:
        return {
            "network": self.network,
            "can_id": self.can_id,
            "extended": self.extended,
            "fd_format": self.fd_format,
            "enabled": self.enabled,
        }


@dataclass(frozen=True)
class CanRoutingConfig:
    version: int
    config_hash: str
    rx_routes: tuple[CanRoute, ...]
    tx_allow: tuple[CanTxRule, ...]

    def to_transport_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.version,
            "config_hash": self.config_hash,
            "rx_routes": [route.to_dict() for route in self.rx_routes],
            "tx_allow": [rule.to_dict() for rule in self.tx_allow],
        }

    def matches_rx(self, network: str, can_id: int, extended: bool, fd_format: bool) -> bool:
        enabled = [route for route in self.rx_routes if route.enabled]
        if not enabled:
            return True
        key = (network, can_id, extended, fd_format)
        return any(route.key() == key for route in enabled)

    def matches_tx(self, network: str, can_id: int, extended: bool, fd_format: bool) -> bool:
        enabled = [rule for rule in self.tx_allow if rule.enabled]
        if not enabled:
            return True
        key = (network, can_id, extended, fd_format)
        return any(rule.key() == key for rule in enabled)


def build_routing_config(data: Mapping[str, Any]) -> CanRoutingConfig:
    schema = _mapping(data.get("schema"))
    version = int(schema.get("version", 1))
    config_hash = str(schema.get("config_hash", "") or data.get("_artifact_hash", ""))
    rx_routes = tuple(_parse_rx_route(item) for item in _list(data.get("rx_routes")))
    tx_allow = tuple(_parse_tx_rule(item) for item in _list(data.get("tx_allow")))
    return CanRoutingConfig(
        version=version,
        config_hash=config_hash,
        rx_routes=rx_routes,
        tx_allow=tx_allow,
    )


def build_routing_config_from_transport(data: Mapping[str, Any]) -> CanRoutingConfig:
    return CanRoutingConfig(
        version=int(data.get("schema_version", 1)),
        config_hash=str(data.get("config_hash", "")),
        rx_routes=tuple(_parse_rx_route(item) for item in _list(data.get("rx_routes"))),
        tx_allow=tuple(_parse_tx_rule(item) for item in _list(data.get("tx_allow"))),
    )


def _parse_rx_route(data: Mapping[str, Any]) -> CanRoute:
    return CanRoute(
        network=str(data.get("network", "can0")),
        can_id=_parse_can_id(data.get("can_id", 0)),
        extended=bool(data.get("extended", False)),
        fd_format=bool(data.get("fd_format", False)),
        enabled=bool(data.get("enabled", True)),
        queue=str(data.get("queue", "rx0")),
    )


def _parse_tx_rule(data: Mapping[str, Any]) -> CanTxRule:
    return CanTxRule(
        network=str(data.get("network", "can0")),
        can_id=_parse_can_id(data.get("can_id", 0)),
        extended=bool(data.get("extended", False)),
        fd_format=bool(data.get("fd_format", False)),
        enabled=bool(data.get("enabled", True)),
    )


def _parse_can_id(value: Any) -> int:
    if isinstance(value, int):
        parsed = value
    else:
        parsed = int(str(value), 0)
    if parsed < 0:
        raise ValueError("CAN ID must be >= 0")
    return parsed


def _mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    return {}


def _list(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]
