#!/usr/bin/env python3
"""Mock discovery CLI that reads firmware/state/device_info.json."""
import argparse
import json
from pathlib import Path

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent


def load_device_info(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"No device info found at {path}. Run deploy_project.py first.")
    return json.loads(path.read_text(encoding="utf-8"))


def print_summary(info: dict) -> None:
    print(f"Device ID:    {info.get('device_id', 'unknown')}")
    print(f"Device Name:  {info.get('device_name', 'unknown')}")
    print(f"Project:      {info.get('project', '-')}")
    print(f"Last Deploy:  {info.get('last_deploy', '-')}")
    print(f"Param Hash:   {info.get('parameters_hash', '-')}")
    print("Slots:")
    for slot in info.get("slots", []):
        status = "occupied" if slot.get("occupied") else "free"
        print(f"  Slot {slot['id']}: {slot['mode']} ({status})")
    print("Artifacts:")
    for key, value in info.get("active_artifacts", {}).items():
        print(f"  {key}: {value}")


def main() -> None:
    parser = argparse.ArgumentParser(description="List discovered mock devices")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--device-info", type=Path, help="Optional explicit device info path")
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of summary")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    info_path = args.device_info or (device_root / "state" / "device_info.json")
    info = load_device_info(info_path)
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        print_summary(info)


if __name__ == "__main__":
    main()
