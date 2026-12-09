"""Load versioned diagnostics profiles and reserve them independently of user signals."""
import json
from pathlib import Path

PROFILE_FILE = Path(__file__).with_name("system_profiles_v1.json")


def logging_plan(user_channels, *, optional=(), optional_bytes_per_s=0):
    """Build the host admission plan. Keep the two capacity ledgers separate."""
    profiles = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
    core = profiles["SystemCore"]
    optional_names = tuple(optional)
    if len(set(optional_names)) != len(optional_names):
        raise ValueError("duplicate optional profile")
    if any(name not in profiles or profiles[name]["mandatory"] for name in optional_names):
        raise ValueError("unknown optional profile")
    selected = [profiles[name] for name in optional_names]
    demand = sum(
        sum(channel["rate_hz"] * 64 for channel in entry["periodic"])
        + sum(event["max_rate_hz"] * 192 for event in entry["events"])
        for entry in selected
    )
    if optional_bytes_per_s < demand:
        raise ValueError("insufficient optional diagnostics reservation")
    user = list(dict.fromkeys(user_channels))
    if len(user) > 32768:
        raise ValueError("user channel limit exceeded")
    mandatory = [channel["uuid"] for channel in core["periodic"]]
    return {
        "user_channels": user,
        "recorded_channels": list(dict.fromkeys(mandatory + user + [
            channel["uuid"] for profile in selected for channel in profile["periodic"]
        ])),
        "system_core": core,
        "optional": selected,
        "optional_modeled_bytes_per_s": demand,
    }
