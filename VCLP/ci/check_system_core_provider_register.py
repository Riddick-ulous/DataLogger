"""Check provider-register coverage without changing System Core V1 identities."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
profile = json.loads((ROOT / "core/diagnostics/system_profiles_v1.json").read_text())["SystemCore"]
register = json.loads((ROOT / "architecture/verification/system-core-provider-register-v1.json").read_text())
periodic = register["periodic_channels"]
events = register["event_kinds"]

assert register["profile_uuid"] == profile["uuid"]
assert register["profile_version"] == [profile["major"], profile["minor"]]
assert len(periodic) == len(profile["periodic"]) == 76
assert len(events) == len(profile["events"]) == 19
assert [(item["name"], item["uuid"]) for item in periodic] == [
    (item["name"], item["uuid"]) for item in profile["periodic"]
]
assert [(item["code"], item["name"], item["uuid"]) for item in events] == [
    (item["code"], item["name"], item["uuid"]) for item in profile["events"]
]
for item in periodic:
    assert item["owner"] and item["authoritative_source"]
    assert set(item["availability"]) == {"local_authored_sil", "split_owner_sil", "rk3506b", "rk3576"}
    assert item["implementation_status"]
for item in events:
    assert item["source_status"] and item["authoritative_source"]
print("PASS: 76 System Core channel and 19 event UUIDs match V1; provider owners and capability states are explicit")
