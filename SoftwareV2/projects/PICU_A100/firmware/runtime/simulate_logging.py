#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path


def detect_repo_root(script_path: Path) -> Path:
    for parent in script_path.parents:
        if (parent / "sysadmin").is_dir():
            return parent
    return script_path.parents[2]


SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = detect_repo_root(SCRIPT_PATH)
PROJECT_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_ROOT = REPO_ROOT / "sysadmin"
SCRIPTS_DIR = SYSADMIN_ROOT / "scripts"
for path in (SCRIPTS_DIR, SYSADMIN_ROOT):
    if str(path) not in sys.path:
        sys.path.append(str(path))

from config_loader import load_project_config  # type: ignore

from logger_core import (  # noqa: E402
    build_gain_offset_map,
    load_config,
    load_log_layout,
    load_parameters,
    prepare_schedule,
    resolve_metrics_provider,
    select_log_parameters,
    update_laplist,
    write_log,
)
from logger_core.metrics import configure_synthetic_signals  # noqa: E402

PROJECT_CONFIG = load_project_config(PROJECT_ROOT)
DEFAULT_DEVICE_ROOT = Path(PROJECT_CONFIG["project"]["device_root"])

def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate logging runtime")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
    parser.add_argument("--parameters", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--log-layout", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--counter", type=Path)
    parser.add_argument("--laplist", type=Path)
    parser.add_argument("--cycles", type=int, default=100)
    parser.add_argument("--metrics-source", choices=["auto", "synthetic", "windows"], default="auto")
    parser.add_argument("--metrics-module", default="modules.windows_system")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    artefact_dir = device_root / "artefacts" / "active"
    parameters_path = args.parameters or (artefact_dir / "parameters.toml")
    config_path = args.config or (artefact_dir / "config.toml")
    log_layout_path = args.log_layout or (artefact_dir / "log_layout.toml")
    output_dir = args.output_dir or (device_root / "logs")
    counter_path = args.counter or (device_root / "state" / "log_counter.txt")
    laplist_path = args.laplist or (device_root / "logs" / "laplist.toml")

    synthetic_path = artefact_dir / "synthetic_signals.toml"
    configure_synthetic_signals(synthetic_path)

    params = load_parameters(parameters_path)
    if not params:
        raise SystemExit("Parameter file is empty. Run merge_params.py first.")
    layout = load_log_layout(log_layout_path)
    selected = select_log_parameters(params, layout)
    base_rate_hz = prepare_schedule(selected)
    _config = load_config(config_path)
    gain_offsets = build_gain_offset_map(_config)
    metrics_sampler = resolve_metrics_provider(args.metrics_source, args.metrics_module)
    if args.metrics_source != "synthetic" and metrics_sampler is None:
        print("[info] falling back to synthetic metrics")
    logfile, entry_count = write_log(
        selected,
        base_rate_hz,
        output_dir,
        counter_path,
        args.cycles,
        gain_offsets,
        metrics_sampler,
    )
    log_counter = int(counter_path.read_text(encoding="utf-8"))
    update_laplist(logfile, laplist_path, log_counter)
    print(
        f"Created log {logfile} at base_rate={base_rate_hz}Hz with "
        f"{len(selected)} parameters and {entry_count} samples"
    )


if __name__ == "__main__":
    main()
