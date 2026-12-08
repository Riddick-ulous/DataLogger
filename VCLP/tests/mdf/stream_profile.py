"""Paced, bounded-chunk MDF4 host writer experiment; not target ingestion."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
from queue import Full
import resource
import subprocess
import sys
from threading import Thread
import time

import asammdf
import mdfreader
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from services.mdf.standard_can_probe import append_standard_can, can_batch, four_bus_batch
from services.mdf.capture_queue import CaptureOverflow, CaptureQueue


SYSTEM_CHANNELS = (
    "System.Logging.State", "System.Logging.Dropped", "System.CPU.Load",
    "System.RAM.Used", "System.Queue.HighWater", "System.CAN.Load",
    "System.CAN.Errors", "System.Clock.Quality", "System.Storage.Free",
    "System.Power.Voltage",
)


def run(output: Path, channels: int, rate_hz: int, duration_s: int,
        batch_s: int = 1, paced: bool = True, writer_delay_s: float = 0,
        can_frames_per_bus_s: int = 0) -> dict:
    if not (1 <= channels <= 1024 and 1 <= rate_hz <= 2000 and
            1 <= duration_s <= 60 and 1 <= batch_s <= duration_s and
            duration_s % batch_s == 0 and writer_delay_s >= 0 and
            0 <= can_frames_per_bus_s <= 100_000 and
            (can_frames_per_bus_s == 0 or batch_s == 1)):
        raise ValueError("profile outside bounded host experiment")
    output.parent.mkdir(parents=True, exist_ok=True)
    count = rate_hz * batch_s
    quality = np.ones(count, dtype=np.uint8)
    chunks = duration_s // batch_s
    start = time.perf_counter()
    cpu_start = time.process_time()
    max_lateness_s = 0.0
    capture_queue = CaptureQueue(capacity=2)
    writer_faults = []

    def writer() -> None:
        try:
            with asammdf.MDF(version="4.20") as recording:
                group = system_group = can_group = event_group = None
                while True:
                    block = capture_queue.receive()
                    if block is None:
                        break
                    if writer_delay_s:
                        time.sleep(writer_delay_s)
                    batch, timestamps, increments, system_time, system_values, event_ns, dataset_id = block
                    if group is None:
                        signals = []
                        for channel in range(channels):
                            name = f"User.{channel:05d}"
                            signals.append(asammdf.Signal(samples=increments + np.float32(channel),
                                                          timestamps=timestamps, name=name))
                            signals.append(asammdf.Signal(samples=quality, timestamps=timestamps,
                                                          name=name + ".quality"))
                        group = recording.append(signals, common_timebase=True)
                        system_group = recording.append([
                            asammdf.Signal(samples=value, timestamps=system_time, name=name)
                            for name, value in zip(SYSTEM_CHANNELS, system_values)
                        ], common_timebase=True)
                        frames, can_time = (four_bus_batch(batch, can_frames_per_bus_s)
                                            if can_frames_per_bus_s else can_batch(batch * batch_s))
                        can_group = append_standard_can(recording, frames, can_time)
                        event_group = recording.append([
                            asammdf.Signal(samples=np.array([1], dtype=np.uint8),
                                            timestamps=event_ns / 1e9, name="Event.Code"),
                            asammdf.Signal(samples=dataset_id, timestamps=event_ns / 1e9,
                                            name="Event.DatasetID"),
                            asammdf.Signal(samples=event_ns, timestamps=event_ns / 1e9,
                                            name="Event.source_ns"),
                        ], common_timebase=True)
                    else:
                        values = [(timestamps, None)]
                        for channel in range(channels):
                            values.append((increments + np.float32(channel), None))
                            values.append((quality, None))
                        recording.extend(group, values)
                        recording.extend(system_group, [(system_time, None)] +
                                         [(value, None) for value in system_values])
                        frames, can_time = (four_bus_batch(batch, can_frames_per_bus_s)
                                            if can_frames_per_bus_s else can_batch(batch * batch_s))
                        recording.extend(can_group, [(can_time, None), (frames, None)])
                        recording.extend(event_group, [
                            (event_ns.astype(np.float64) / 1e9, None),
                            (np.array([1], dtype=np.uint8), None),
                            (dataset_id, None), (event_ns, None),
                        ])
                recording.save(output, overwrite=True)
        except Exception as error:
            writer_faults.append(error)

    writer_thread = Thread(target=writer, name="mdf-host-writer")
    writer_thread.start()
    try:
        for batch in range(chunks):
            deadline = start + batch * batch_s
            if paced:
                remaining = deadline - time.perf_counter()
                if remaining > 0:
                    time.sleep(remaining)
            max_lateness_s = max(max_lateness_s, time.perf_counter() - deadline)
            sample_indices = np.arange(batch * count, (batch + 1) * count,
                                       dtype=np.int64)
            timestamps = sample_indices.astype(np.float64) / rate_hz
            increments = sample_indices.astype(np.float32) * np.float32(0.25)
            system_time = np.array([batch * batch_s + 0.5], dtype=np.float64)
            system_values = [np.array([batch + index], dtype=np.float32)
                             for index in range(len(SYSTEM_CHANNELS))]
            event_ns = np.array([batch * batch_s * 1_000_000_000 + 500_000_000],
                                dtype=np.uint64)
            dataset_id = np.frombuffer(hashlib.sha256(f"dataset:{batch}".encode()).digest(),
                                       dtype=np.uint8).reshape(1, 32)
            for array in (timestamps, increments, system_time, event_ns, dataset_id,
                          *system_values):
                array.setflags(write=False)
            if writer_faults:
                raise RuntimeError("MDF writer failed") from writer_faults[0]
            try:
                capture_queue.submit((batch, timestamps, increments, system_time,
                                      system_values, event_ns, dataset_id))
            except CaptureOverflow as error:
                raise CaptureOverflow(f"capture queue full at batch {batch}",
                                      error.capacity, error.peak_depth,
                                      error.rejected_blocks) from error
        if paced:
            remaining = start + duration_s - time.perf_counter()
            if remaining > 0:
                time.sleep(remaining)
    finally:
        while writer_thread.is_alive():
            try:
                capture_queue.close(timeout=0.1)
                break
            except Full:
                if writer_faults:
                    break
        writer_thread.join()
    if writer_faults:
        raise RuntimeError("MDF writer failed") from writer_faults[0]
    write_wall_s = time.perf_counter() - start
    write_cpu_s = time.process_time() - cpu_start
    reader_start = time.perf_counter()
    metadata = mdfreader.Mdf(str(output), no_data_loading=True)
    user_names = {name for name in metadata if name.startswith("User.") and
                  not name.endswith(".quality")}
    quality_names = {name for name in metadata if name.endswith(".quality")}
    if len(user_names) != channels or len(quality_names) != channels:
        raise AssertionError("independent reader channel count mismatch")
    reader = mdfreader.Mdf(str(output), channel_list=[
        "User.00000", "User.00000.quality",
        f"User.{channels - 1:05d}", f"User.{channels - 1:05d}.quality",
    ])
    for channel in {0, channels - 1}:
        name = f"User.{channel:05d}"
        actual = reader.get_channel_data(name)
        expected = np.arange(rate_hz * duration_s, dtype=np.float32) * np.float32(0.25)
        expected += np.float32(channel)
        if not np.array_equal(actual, expected):
            raise AssertionError(f"independent reader mismatch: {name}")
        if not np.array_equal(reader.get_channel_data(name + ".quality"),
                              np.ones(len(expected), dtype=np.uint8)):
            raise AssertionError(f"independent quality mismatch: {name}")
        master = reader.get_channel_master(name)
        if reader.get_channel_master(name + ".quality") != master or not np.allclose(
            reader.get_channel_data(master),
            np.arange(rate_hz * duration_s, dtype=np.float64) / rate_hz,
            rtol=0, atol=1e-9
        ):
            raise AssertionError(f"independent timebase mismatch: {name}")
    auxiliary = mdfreader.Mdf(str(output), channel_list=[
        "CAN_DataFrame.ID", "CAN_DataFrame.DataLength", "CAN_DataFrame.BusChannel", "Event.Code",
        "Event.DatasetID", *SYSTEM_CHANNELS,
    ])
    expected_can = (duration_s * 4 * can_frames_per_bus_s
                    if can_frames_per_bus_s else chunks * 3)
    if len(auxiliary.get_channel_data("CAN_DataFrame.ID")) != expected_can or len(
        auxiliary.get_channel_data("Event.Code")
    ) != chunks:
        raise AssertionError("independent CAN/event count mismatch")
    if can_frames_per_bus_s:
        buses = auxiliary.get_channel_data("CAN_DataFrame.BusChannel")
        if any(np.count_nonzero(buses == bus) != duration_s * can_frames_per_bus_s
               for bus in range(4)):
            raise AssertionError("independent four-bus distribution mismatch")
    for name in SYSTEM_CHANNELS:
        if len(auxiliary.get_channel_data(name)) != chunks:
            raise AssertionError(f"independent system channel count mismatch: {name}")
    reader_wall_s = time.perf_counter() - reader_start
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "target": "Linux host", "format": "MDF 4.20",
        "capture_mode": "paced synthetic producer with bounded host capture queue, no target input",
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "writer_version": version("asammdf"), "reader_version": version("mdfreader"),
        "channels": channels, "rate_hz": rate_hz, "duration_s": duration_s,
        "batch_s": batch_s, "user_samples": channels * rate_hz * duration_s,
        "provisional_system_channels": list(SYSTEM_CHANNELS),
        "raw_can_frames": expected_can, "can_frames_per_bus_s": can_frames_per_bus_s,
        "event_count": chunks,
        "verified_channels": sorted({0, channels - 1}),
        "max_batch_start_lateness_s": max_lateness_s,
        "capture_queue_capacity": capture_queue.capacity,
        "capture_queue_peak_depth": capture_queue.peak_depth,
        "capture_queue_drops": capture_queue.rejected_blocks,
        "fault_injection_writer_delay_s": writer_delay_s,
        "write_wall_s": write_wall_s, "write_cpu_s": write_cpu_s,
        "reader_wall_s": reader_wall_s,
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "file_bytes": output.stat().st_size, "file_sha256": digest,
        "outcome": "pass",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channels", type=int, required=True)
    parser.add_argument("--rate-hz", type=int, required=True)
    parser.add_argument("--duration-s", type=int, required=True)
    parser.add_argument("--batch-s", type=int, default=1)
    parser.add_argument("--unpaced", action="store_true")
    parser.add_argument("--writer-delay-ms", type=float, default=0,
                        help="host-only writer stall injection")
    parser.add_argument("--can-frames-per-bus-s", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.output, args.channels, args.rate_hz, args.duration_s,
                     args.batch_s, not args.unpaced, args.writer_delay_ms / 1000,
                     args.can_frames_per_bus_s)
    except Exception as error:
        result = {"outcome": "fail", "error": str(error),
                  "capture_mode": "bounded host capture queue",
                  "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()}
        if isinstance(error, CaptureOverflow):
            result.update(capture_queue_capacity=error.capacity,
                          capture_queue_peak_depth=error.peak_depth,
                          capture_queue_drops=error.rejected_blocks)
        args.output.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
    args.output.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
