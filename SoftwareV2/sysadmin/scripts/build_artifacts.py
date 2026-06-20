#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = SCRIPT_PATH.parent
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SYSADMIN_SCRIPTS))

from deploy_project import run_build  # type: ignore


def main() -> None:
    parser = argparse.ArgumentParser(description="Build SysAdmin artefacts without deploying or copying them.")
    parser.add_argument(
        "--project-root",
        type=Path,
        help="Accepted for TUI/project-context compatibility; current build inputs are sysadmin-local.",
    )
    parser.parse_args()
    run_build()
    print("Build artefacts completed.")


if __name__ == "__main__":
    main()
