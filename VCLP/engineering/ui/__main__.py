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
    parser.add_argument("--mdf", type=Path)
    parser.add_argument("--cluster-chart-source", type=Path, help="Local pinned chart-analysis checkout for SysInspect")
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
        window = SysInspect(layout=args.workspace, chart_source=args.cluster_chart_source)
        if args.mdf:
            window.open_recording(args.mdf)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
