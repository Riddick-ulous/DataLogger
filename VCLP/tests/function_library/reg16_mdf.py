#!/usr/bin/env python3
"""Opt-in REG-16 full-path fixture. Uses the existing Python recorder and mdfreader.

No numerical output is synthesized in Python. Native observation lines and
LocalCalibration events are submitted to SegmentWriter during the run.
"""
import argparse
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import tempfile
from pathlib import Path
from uuid import UUID

from reg16_authorized import execute, require

ROOT = Path(__file__).resolve().parents[2]
NAMES = {3: 'REG16.Original', 4: 'REG16.Corrected', 5: 'REG16.SelectedSource'}
FIELDS = {'Quality': 'quality', 'Type': 'type', 'SourceNs': 'source_ns',
          'SourceSeq': 'source_seq', 'Epoch': 'epoch', 'Node': 'node',
          'Core': 'core', 'Task': 'task', 'Domain': 'domain',
          'Generation': 'generation', 'Commit': 'commit', 'Release': 'release',
          'DispatchNs': 'dispatch_ns', 'CaptureDroppedBefore': 'capture_drops'}


def dependencies(requirements):
    pins, missing = {}, []
    for line in requirements.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        package, expected = line.split('==', 1)
        try:
            actual = version(package)
        except PackageNotFoundError:
            actual = None
        pins[package] = {'expected': expected, 'actual': actual}
        if actual != expected:
            missing.append(package)
    require({'asammdf', 'mdfreader', 'numpy'} <= pins.keys(), 'incomplete MDF requirements')
    return pins, missing


class Recording:
    def __init__(self, root, catalog, initial, target):
        # Import only after explicit dependency admission.
        from services.calibration.journal import CalibrationEvents, FileJournal
        from services.mdf.committed import Observation
        from services.mdf.segment_writer import SegmentWriter, Window

        self.root, self.catalog, self.initial, self.target = root, catalog, initial, target
        self.Observation, self.Window = Observation, Window
        self.encoder = CalibrationEvents(UUID(hex='10'+'00'*15), UUID(int=4), UUID(int=5),
                                         generation=3, domain=9, node=1, core=0, epoch=1)
        self.writer = SegmentWriter(root, NAMES, catalog=catalog, datasets=(initial, target),
                                    activation_events=True, depth=64)
        self.journal = FileJournal(root / 'transactions.jsonl')
        self.events = []

    def __enter__(self):
        try:
            self.submit_events((self.encoder.checkpoint(0, self.initial.identity),), 0)
        except BaseException as error:
            self.writer.fail_input(error)
            self.writer.close()
            raise
        return self

    def __exit__(self, kind, error, traceback):
        if error is not None:
            self.writer.fail_input(error)
        self.report = self.writer.close()
        if error is None:
            require(self.report['status'] == 'COMPLETE', self.report)
        return False

    def submit_events(self, events, now):
        require(self.writer.submit(self.Window(events=events, end_ns=now)), 'calibration event rejected')
        self.events.extend(event.encode() for _, event in events)

    def transition(self, entry):
        self.journal(entry)
        self.submit_events(self.encoder.transition(entry), entry.time_ns)

    def frame(self, lines, now):
        rows = tuple(self.Observation.from_native_line(line) for line in lines)
        require(bool(rows) and all(row.dispatch_ns == now for row in rows), 'invalid live capture frame')
        self.encoder.epoch = rows[0].epoch
        require(self.writer.submit(self.Window(rows, end_ns=now)), 'native Capture window rejected')


def readback(recording, native):
    import mdfreader
    import numpy as np
    from core.datasets.revision import CheckpointHistory, checkpoints_from_events
    from services.mdf.segment_writer import recover_capture

    recovered = recover_capture(recording.root)
    require(recovered['status'] == 'COMPLETE', recovered)
    events, actual, files = [], [], []
    # Only independently integrity-verified committed segments are admitted.
    for name in recovered['segments']:
        path = recording.root / name
        files.append({'name': name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        reader = mdfreader.Mdf(str(path))
        if 'System.Event.RecordV1' in reader:
            events.extend(bytes(row) for row in reader.get_channel_data('System.Event.RecordV1'))
        segment_rows = []
        for slot, channel in NAMES.items():
            if channel not in reader:
                continue
            values = np.asarray(reader.get_channel_data(channel))
            dtype = '<f8' if slot != 5 else '<u4'
            require(values.dtype.kind == ('f' if slot != 5 else 'u') and
                    values.dtype.itemsize == (8 if slot != 5 else 4), 'MDF scalar type differs')
            bits = np.asarray(values, dtype=dtype).view('<u8' if slot != 5 else '<u4')
            fields = {attr: list(map(int, reader.get_channel_data(f'{channel}.{suffix}')))
                      for suffix, attr in FIELDS.items()}
            boot = [list(map(int, reader.get_channel_data(f'{channel}.Boot{i}'))) for i in (0, 8)]
            revision = [list(map(int, reader.get_channel_data(f'{channel}.ParameterRevision{i}')))
                        for i in (0, 8, 16, 24)]
            present = list(map(int, reader.get_channel_data(f'{channel}.ParameterRevisionPresent')))
            require(all(len(col) == len(bits) for col in (*fields.values(), *boot, *revision, present)),
                    'MDF metadata length mismatch')
            require(all(p == 1 for p in present), 'missing calibration revision')
            for i, value in enumerate(bits):
                row = {attr: column[i] for attr, column in fields.items()}
                row.update(slot=slot, bits=int(value), boot=b''.join(col[i].to_bytes(8, 'big') for col in boot).hex(),
                           revision=b''.join(col[i].to_bytes(8, 'big') for col in revision).hex())
                segment_rows.append(row)
        if segment_rows:
            anchors = checkpoints_from_events(bytes(data) for data in reader.get_channel_data(
                'Calibration.SegmentAnchor.RecordV1'))
            objects = {identity: (recording.root / f'dataset-{identity}.json').read_bytes() for _, identity in anchors}
            isolated = CheckpointHistory(recording.catalog, anchors, objects)
            for row in segment_rows:
                require(isolated.at(row['dispatch_ns']).identity == row['revision'], 'segment anchor revision mismatch')
        actual.extend(segment_rows)
    require(events == recording.events, 'independent MDF calibration event payload differs')
    key = lambda row: (row['commit'], row['slot'])
    require(sorted(actual, key=key) == sorted(native['observations'], key=key), 'independent MDF readback differs from native observations')
    checkpoints = checkpoints_from_events(events, group=recording.encoder.group)
    require(checkpoints == tuple(tuple(c) for c in native['checkpoints']), 'MDF calibration checkpoint differs')
    artifacts = {identity: (recording.root / f'dataset-{identity}.json').read_bytes() for _, identity in checkpoints}
    history = CheckpointHistory(recording.catalog, checkpoints, artifacts)
    for row in actual:
        require(history.at(row['dispatch_ns']).identity == row['revision'], 'MDF Dataset history mismatch')
    journal = [json.loads(line) for line in (recording.root / 'transactions.jsonl').read_text(encoding='utf-8').splitlines()]
    require(journal == [{key: value for key, value in entry.items() if value is not None} for entry in native['journal']], 'durable journal differs')
    require(any(e['actor'] == 'viewer' and e['outcome'] == 'REJECTED' for e in journal), 'missing durable denial')
    require(any(e['phase'] == 'ABORT' and e['outcome'] == 'SUCCEEDED' for e in journal), 'missing durable abort')
    return {'status': 'PASS', 'mdf_rows': len(actual), 'commits': len({r['commit'] for r in actual}),
            'checkpoints': checkpoints, 'segments': files, 'writer': recovered['capture_report'],
            'observations_sha256': hashlib.sha256(json.dumps(sorted(actual, key=key), sort_keys=True).encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', type=Path, required=True)
    parser.add_argument('--recording', type=Path, help='new session path; default is a unique directory beside output')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--requirements', type=Path, default=ROOT / 'ci/mdf-poc-requirements.txt')
    args = parser.parse_args()
    result = {'schema_version': 1, 'status': 'NOT_RUN', 'target_wcet_ns': None}
    try:
        pins, missing = dependencies(args.requirements)
        result['dependencies'] = pins
        if missing:
            result.update(status='BLOCKED', reason='Pinned MDF dependencies unavailable', incompatible=missing)
            return 2
        if args.recording is None:
            args.recording = Path(tempfile.mkdtemp(prefix='reg16-mdf-', dir=args.output.parent)) / 'session'
        require(not args.recording.exists(), 'recording directory must be new')
        result['recording'] = str(args.recording.resolve())
        created = []

        def factory(catalog, initial, target):
            item = Recording(args.recording, catalog, initial, target)
            created.append(item)
            return item

        native = execute(args.native.resolve(), factory)
        result.update(native=native, mdf=readback(created[0], native), status='PASS')
        return 0
    except Exception as error:
        result.update(status='FAIL', reason=f'{type(error).__name__}: {error}')
        raise
    finally:
        args.output.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
        print(f"REG-16 MDF {result['status']}: {result.get('reason', 'native Capture and independent readback verified')}")


if __name__ == '__main__':
    raise SystemExit(main())
