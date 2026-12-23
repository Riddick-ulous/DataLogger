"""Bounded authored Host delivery budgets within the central acquisition pool."""

# Combined maxima stay below the central 4099 routes and 8192 queue cells,
# including its internal subscriptions. Physical resource admission is separate.
DEFAULT_STREAMING = {
    'measurement_slots': 64, 'measurement_cells': 1024,
    'telemetry_streams': 4, 'telemetry_channels': 16,
    'publication_blocks': 16,
}
MAX_STREAMING = {
    'measurement_slots': 128, 'measurement_cells': 4096,
    'telemetry_streams': 8, 'telemetry_channels': 16,
    'publication_blocks': 64,
}


def streaming_profile(overrides):
    if not isinstance(overrides, dict) or not overrides.keys() <= MAX_STREAMING.keys():
        raise ValueError('Invalid authored streaming profile')
    profile = DEFAULT_STREAMING | overrides
    if any(type(value) is not int or not 1 <= value <= MAX_STREAMING[key] for key, value in profile.items()):
        raise ValueError('Authored streaming budget outside the Host envelope')
    return profile
