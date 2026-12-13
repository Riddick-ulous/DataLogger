"""Host MDF4 sink for committed scalar observations from a bounded capture window."""
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

import asammdf
import numpy as np

from core.can.frame import CanFrame
from services.mdf.standard_can_probe import CAN_DTYPE, append_standard_can


@dataclass(frozen=True)
class InputOrigin:
    bits: int
    source_ns: int
    quality: int
    override_id: int
    effective_bits: int | None = None
    effective_source_ns: int | None = None
    effective_quality: int | None = None


@dataclass(frozen=True)
class Observation:
    boot: bytes
    node: int
    core: int
    task: int
    domain: int
    release: int
    commit: int
    dispatch_ns: int
    generation: int
    dropped_before: int
    slot: int
    bits: int
    source_ns: int
    source_seq: int
    epoch: int
    quality: int
    type: int
    parameter_revision: bytes = b""
    capture_ns: int | None = None
    scheduled_ns: int | None = None
    held: bool = False
    input_origin: InputOrigin | None = None

    @classmethod
    def from_native_line(cls, line):
        values, _, revision = line.partition(";")
        boot, *fields = values.split(",")
        digest = bytes.fromhex(revision)
        if digest and len(digest) != 32:
            raise ValueError("invalid native parameter revision")
        return cls(bytes.fromhex(boot), *map(int, fields), parameter_revision=digest)


TYPES = {
    1: "u1", 2: "i1", 3: "<u2", 4: "<i2", 5: "<u4", 6: "<i4",
    7: "<u8", 8: "<i8", 9: "<f4", 10: "<f8", 11: "u1", 12: "<i4",
}


def write_committed(path, observations, names, *, raw_frames=(), terminal_loss=0,
                    session_end_ns=0, core=(), core_events=(), lookups=(), anchors=(), group_channels=1, timings=None):
    """Write one admitted capture window; the caller owns its size limit."""
    if type(group_channels) is not int or not 1 <= group_channels <= 32:
        raise ValueError("invalid MDF channel grouping")
    started = perf_counter()
    grouped = defaultdict(list)
    for row in observations:
        if len(row.boot) != 16 or row.slot not in names or row.type not in TYPES:
            raise ValueError("invalid committed observation")
        if row.parameter_revision and len(row.parameter_revision) != 32:
            raise ValueError("invalid parameter revision digest")
        grouped[row.slot].append(row)
    parsed = perf_counter()
    append_s = 0.
    with asammdf.MDF(version="4.20") as recording:
        pending, last_timebase, pending_count = [], None, 0
        def append_pending():
            nonlocal append_s
            if pending:
                begin = perf_counter()
                recording.append(pending, common_timebase=True)
                append_s += perf_counter() - begin
                pending.clear()

        for slot, rows in sorted(grouped.items()):
            first = rows[0]
            key = lambda row: (row.boot, row.node, row.core, row.task, row.domain,
                               row.generation, row.type)
            if any(key(row) != key(first) for row in rows):
                raise ValueError("commit source or type changed within recording group")
            sampled = first.capture_ns is not None
            if any((row.capture_ns is not None) != sampled for row in rows):
                raise ValueError("mixed observation timebases in recording group")
            if any(current.dispatch_ns < previous.dispatch_ns or current.commit < previous.commit
                   or (current.commit == previous.commit and not (sampled and current.held))
                   for previous, current in zip(rows, rows[1:])):
                raise ValueError("nonmonotonic committed group")
            timebase = tuple(row.capture_ns if sampled else row.dispatch_ns for row in rows)
            if any(previous > current for previous, current in zip(timebase, timebase[1:])):
                raise ValueError("nonmonotonic committed group")
            name = names[slot]
            dtype = np.dtype(TYPES[first.type])
            samples = np.asarray([row.bits for row in rows],
                                 dtype=np.dtype(f"<u{dtype.itemsize}")).view(dtype)
            stamps = np.asarray(timebase, dtype=np.float64) / 1e9
            signals = [asammdf.Signal(samples, stamps, name=name)]
            fields = {
                "Quality": ("u1", "quality"), "Type": ("u1", "type"),
                "SourceNs": ("<u8", "source_ns"), "SourceSeq": ("<u4", "source_seq"),
                "Epoch": ("<u4", "epoch"), "Node": ("u1", "node"),
                "Core": ("u1", "core"), "Task": ("<u4", "task"),
                "Domain": ("<u2", "domain"), "Generation": ("<u4", "generation"),
                "Commit": ("<u8", "commit"), "Release": ("<u8", "release"),
                "DispatchNs": ("<u8", "dispatch_ns"),
                "CaptureDroppedBefore": ("<u4", "dropped_before"),
            }
            if sampled:
                fields.update(CaptureNs=("<u8", "capture_ns"), ScheduledNs=("<u8", "scheduled_ns"),
                              Held=("u1", "held"))
            for field, (component_type, attr) in fields.items():
                values = np.asarray([getattr(row, attr) for row in rows], dtype=component_type)
                signals.append(asammdf.Signal(values, stamps, name=f"{name}.{field}"))
            if any(row.input_origin is not None for row in rows):
                for suffix, dtype, attr in (
                        ("Present", "u1", None), ("Bits", "<u8", "bits"), ("SourceNs", "<u8", "source_ns"),
                        ("Quality", "u1", "quality"), ("OverrideId", "<u8", "override_id")):
                    evidence = np.asarray([
                        getattr(row.input_origin, attr, 0) if attr else row.input_origin is not None
                        for row in rows], dtype=dtype)
                    signals.append(asammdf.Signal(evidence, stamps, name=f"{name}.OriginalInput{suffix}"))
            if any(row.input_origin and row.input_origin.effective_bits is not None for row in rows):
                for suffix, dtype, attr in (
                        ("Present", "u1", None), ("Bits", "<u8", "effective_bits"),
                        ("SourceNs", "<u8", "effective_source_ns"), ("Quality", "u1", "effective_quality")):
                    evidence = np.asarray([
                        (getattr(row.input_origin, attr, None) or 0) if attr
                        else row.input_origin is not None and row.input_origin.effective_bits is not None
                        for row in rows], dtype=dtype)
                    signals.append(asammdf.Signal(evidence, stamps, name=f"{name}.EffectiveInput{suffix}"))
            for offset in (0, 8):
                boot = np.asarray([int.from_bytes(row.boot[offset:offset + 8], "big")
                                   for row in rows], dtype="<u8")
                signals.append(asammdf.Signal(boot, stamps, name=f"{name}.Boot{offset}"))
            if any(row.parameter_revision for row in rows):
                present = np.asarray([bool(row.parameter_revision) for row in rows], dtype="u1")
                signals.append(asammdf.Signal(present, stamps, name=f"{name}.ParameterRevisionPresent"))
                for offset in range(0, 32, 8):
                    words = np.asarray([
                        int.from_bytes(row.parameter_revision[offset:offset + 8], "big")
                        for row in rows
                    ], dtype="<u8")
                    signals.append(asammdf.Signal(words, stamps,
                                                  name=f"{name}.ParameterRevision{offset}"))
            timebase = timebase if group_channels > 1 else None
            if pending_count == group_channels or (pending and timebase != last_timebase):
                append_pending()
                pending_count = 0
            pending.extend(signals)
            pending_count += 1
            last_timebase = timebase
        append_pending()
        if raw_frames:
            append_raw_observations(recording, raw_frames)
        if terminal_loss:
            recording.append([
                asammdf.Signal(np.asarray([terminal_loss], dtype=np.uint32),
                              np.asarray([session_end_ns / 1e9]),
                              name="Capture.TerminalRejectedBlocks"),
            ], common_timebase=True)
        if core:
            append_core(recording, core, session_end_ns)
        if core_events:
            stamps = np.asarray([time for time, _ in core_events], dtype=np.float64) / 1e9
            blocks = np.asarray([np.frombuffer(event.encode(), dtype=np.uint8)
                                 for _, event in core_events], dtype=np.uint8)
            recording.append(asammdf.Signal(blocks, stamps, name="System.Event.RecordV1"))
        if anchors:
            stamps = np.asarray([time for time, _ in anchors], dtype=np.float64) / 1e9
            blocks = np.asarray([np.frombuffer(event.encode(), dtype=np.uint8)
                                 for _, event in anchors], dtype=np.uint8)
            recording.append(asammdf.Signal(blocks, stamps, name="Calibration.SegmentAnchor.RecordV1"))
        if lookups:
            stamps = np.asarray([time for time, *_ in lookups], dtype=np.float64) / 1e9
            blocks = np.asarray([np.frombuffer(payload, dtype=np.uint8)
                                 for *_, payload in lookups], dtype=np.uint8)
            if blocks.shape != (len(lookups), 96):
                raise ValueError("invalid native lookup record")
            recording.append([
                asammdf.Signal(blocks, stamps, name="Calibration.Lookup.RecordV1"),
                asammdf.Signal(np.asarray([row[1] for row in lookups], dtype="<u4"), stamps,
                               name="Calibration.Lookup.Binding"),
                asammdf.Signal(np.asarray([row[2] for row in lookups], dtype="<u8"), stamps,
                               name="Calibration.Lookup.Ordinal"),
                asammdf.Signal(np.asarray([row[3] for row in lookups], dtype="<i4"), stamps,
                               name="Calibration.Lookup.ReleaseStatus"),
                asammdf.Signal(np.asarray([row[4] for row in lookups], dtype="<u8"), stamps,
                               name="Calibration.Lookup.ReleaseSequence"),
            ], common_timebase=True)
        saving = perf_counter()
        recording.save(path, overwrite=True)
        if timings is not None:
            timings.update(grouping_s=parsed - started, construction_s=saving - parsed - append_s,
                           block_append_s=append_s, save_s=perf_counter() - saving)


def append_raw_observations(recording, raw_frames):
    """Host capture records with CAN bus layout and VCLP metadata."""
    dtype = np.dtype(CAN_DTYPE.descr + [
        ("CAN_DataFrame.EDL", "u1"), ("CAN_DataFrame.BRS", "u1"), ("CAN_DataFrame.Dir", "u1"),
        ("CAN_DataFrame.TxRequestId", "<u4"),
        ("CAN_DataFrame.ReceiveNs", "<u8"), ("CAN_DataFrame.Sequence", "<u4"),
        ("CAN_DataFrame.Epoch", "<u4"), ("CAN_DataFrame.Quality", "u1"),
        ("CAN_DataFrame.BootHigh", "<u8"), ("CAN_DataFrame.BootLow", "<u8"),
    ])
    frames = np.zeros(len(raw_frames), dtype=dtype)
    for index, row in enumerate(raw_frames):
        boot = bytes.fromhex(row.boot)
        frame = CanFrame(row.identifier, row.payload, row.dlc, row.extended, row.fd, row.brs)
        if len(boot) != 16 or not 0 <= row.bus < 8:
            raise ValueError("invalid virtual CAN capture record")
        fields = {"ID": frame.identifier, "DLC": frame.dlc, "DataLength": len(frame.payload),
                  "IDE": frame.extended, "Dir": row.tx, "TxRequestId": row.request_id,
                  "BusChannel": row.bus, "SourceNs": row.source_ns, "ReceiveNs": row.rx_ns,
                  "EDL": row.fd, "BRS": row.brs, "Sequence": row.sequence,
                  "Epoch": row.epoch, "Quality": row.quality,
                  "BootHigh": int.from_bytes(boot[:8], "big"),
                  "BootLow": int.from_bytes(boot[8:], "big")}
        for field, value in fields.items():
            frames[f"CAN_DataFrame.{field}"][index] = value
        frames["CAN_DataFrame.DataBytes"][index, :len(row.payload)] = np.frombuffer(row.payload, dtype=np.uint8)
    stamps = frames["CAN_DataFrame.ReceiveNs"].astype(np.float64) / 1e9
    append_standard_can(recording, frames, stamps)


def append_core(recording, core, sample_ns):
    timestamps = np.asarray([sample_ns / 1e9])
    signals = []
    for item in core:
        if item.kind == "array":
            values = np.frombuffer(item.value, dtype=np.uint8).reshape(1, 16)
        else:
            dtype = {"bool": "u1", "u8": "u1", "u32": "<u4", "u64": "<u8"}[item.kind]
            values = np.asarray([item.value], dtype=dtype)
        signals.extend((
            asammdf.Signal(values, timestamps, name=item.name, unit=item.unit, comment=item.uuid),
            asammdf.Signal(np.asarray([item.quality], dtype=np.uint8), timestamps,
                          name=item.name + ".Quality"),
            asammdf.Signal(np.asarray([item.source_ns], dtype="<u8"), timestamps,
                          name=item.name + ".SourceNs"),
        ))
    recording.append(signals, common_timebase=True)
