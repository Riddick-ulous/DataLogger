"""Bounds and wire metadata shared by the authored Host build and owner."""
from core.can.frame import CanFrame, DLC_LENGTHS

# The existing Host recorder admits 16 user channels. Reserve one for output.
MAX_RX_SIGNALS = 15
DEFAULT_RX_SIGNALS = 4


def validate_rx_profile(profile):
    if (not isinstance(profile, dict) or set(profile) != {'signal_limit', 'max_age_ns', 'invalidate_stale'}
            or type(profile['signal_limit']) is not int or not 1 <= profile['signal_limit'] <= MAX_RX_SIGNALS
            or type(profile['max_age_ns']) is not int or not 0 <= profile['max_age_ns'] < 2**64
            or type(profile['invalidate_stale']) is not bool):
        raise ValueError('Invalid authored Host RX budget or freshness policy')
    return profile


def route_frame(route, payload=None):
    dlc = route.get('dlc', 8)
    if type(dlc) is not int or not 0 <= dlc < len(DLC_LENGTHS):
        raise ValueError('Invalid authored RX DLC')
    return CanFrame(route['identifier'], bytes(DLC_LENGTHS[dlc]) if payload is None else payload, dlc,
                    extended=route.get('extended', False), fd=route.get('fd', False))


def route_key(bus, frame):
    return bus, frame.identifier, frame.extended, frame.fd, frame.dlc
