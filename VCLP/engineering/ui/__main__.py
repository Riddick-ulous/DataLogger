"""Launch a separate experimental VCLP desktop application."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application", choices=("findsys", "sysadmin", "sysinspect"))
    parser.add_argument("--endpoint", default="127.0.0.1:7500")
    parser.add_argument("--expected", type=json.loads)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--profile", type=Path, help="Named JSON workspace profile")
    parser.add_argument("--mdf", type=Path, help="MDF file or verified session directory")
    parser.add_argument("--live-profile", type=Path, help="SysInspect telemetry settings and credential file")
    args = parser.parse_args()
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        parser.exit(1, "Install the experimental Qt dependencies in engineering/ui/requirements.txt\n")
    from engineering.ui.qt_desktop import FindSys, SysAdmin
    from engineering.ui.qt_inspect import SysInspect

    app = QApplication(sys.argv[:1])
    if args.application == "findsys":
        window = FindSys(address=args.endpoint, layout=args.workspace)
    elif args.application == "sysadmin":
        window = SysAdmin(address=args.endpoint, expected=args.expected, layout=args.workspace)
    else:
        window = SysInspect(address=args.endpoint, layout=args.workspace)
        if args.live_profile:
            from engineering.ui.desktop_services import endpoint
            profile = json.loads(args.live_profile.read_text())
            credential = json.loads(Path(profile.pop('credentials')).read_text())['reader']
            objects = profile.pop('objects')
            window.configure_live(endpoint(args.endpoint), credential, objects, **profile)
        if args.mdf:
            window.open_recording(args.mdf)
    window.show()
    if args.profile:
        window.load_profile(args.profile)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
