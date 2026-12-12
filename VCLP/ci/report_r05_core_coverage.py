"""Generate R05 coverage from the approved System Core profile."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.diagnostics.profiles import PROFILE_FILE, logging_plan


def report():
    profile = logging_plan([])["system_core"]
    providers = {f"System.Can.{bus}.Rx": "Virtual ECU accepted RX ingress counter"
                 for bus in range(4)}
    providers["System.Logging.Dropped"] = "Native user FIFO rejected observations"
    providers["System.Logging.Committed"] = "Committed native measurement segment files"
    events = {13: "Calibration transaction journal", 16: "Calibration revision checkpoints",
              18: "Native recorder admission and drain"}
    channels = [dict(entry, host_provider=providers.get(entry["name"]),
                     host_availability="valid in connected profile" if entry["name"] in providers
                     else "unavailable in connected profile; VALID cleared",
                     target_availability="requires target provider and verification",
                     evidence="R05-generalized-linux.json" if entry["name"] in providers else None)
                for entry in profile["periodic"]]
    return {"profile_sha256": hashlib.sha256(PROFILE_FILE.read_bytes()).hexdigest(),
            "sampling": "At a due frame on the Virtual ECU logical clock; no synthesized backfill.",
            "event_schema": profile["event_schema"], "approved_reservations": profile["reservation"],
            "channels": channels,
            "events": [dict(entry, host_provider=events.get(entry["code"]),
                            host_status="partial host verification" if entry["code"] in events else "unverified",
                            host_admission="two dedicated critical records per session" if entry["code"] == 18
                            else "separate CAL-D reservation" if entry["code"] in (13, 16) else None)
                       for entry in profile["events"]]}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
