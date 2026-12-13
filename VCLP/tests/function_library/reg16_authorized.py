#!/usr/bin/env python3
"""Connected authorized Dataset -> native UserApp -> Capture, without MDF.

The subprocess returns actual native observations. Python checks them and
records the actual service transitions, never synthesizes output samples.
Logical time is advanced by the fixture on the single dispatch strand.
"""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import json
from pathlib import Path
from struct import pack, unpack
import subprocess
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.catalog.catalog import Catalog
from core.datasets.revision import CheckpointHistory, Dataset
from services.calibration.local import LocalCalibration

GAIN, OFFSET = (str(UUID(int=n)) for n in (7, 8))


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def bits(value):
    return int.from_bytes(pack('<d', value), 'little')


def catalog_fixture():
    names = ('Primary', 'Secondary', 'Clock', 'Original', 'Corrected', 'SelectedSource', 'Gain', 'Offset')
    objects = []
    for index, name in enumerate(names):
        integer = index in (2, 5)
        parameter = index >= 6
        objects.append(dict(object_id=str(UUID(int=index+1)), name='REG16.'+name,
                            source_key='reg16:'+name, kind='parameter' if parameter else 'signal',
                            owner='Ingress' if index < 3 else 'REG16', unit='1', dimension='scalar',
                            type={'kind': 'u32'} if integer else {'kind': 'f64', 'allow_nan': index in (0, 1, 3), 'allow_inf': index in (0, 1, 3)},
                            capabilities=['calibratable'] if parameter else ['measurable', 'loggable']))
    catalog = Catalog(objects, {'1': 'scalar'}, 3)
    require([catalog.handle(obj['object_id']).index for obj in objects] == list(range(8)), 'catalog binding order')
    return catalog


class Bank:
    """Test-only adapter; uses the existing native HostContext bank API."""
    def __init__(self, process, catalog):
        self.process, self.catalog = process, catalog

    def send(self, command):
        self.process.stdin.write(command+'\n')
        self.process.stdin.flush()

    def reply(self):
        line = self.process.stdout.readline()
        require(bool(line), 'native subprocess terminated unexpectedly')
        return line.rstrip('\n')

    def command(self, command, expected='cal 0'):
        self.send(command)
        response = self.reply()
        if response != expected:
            raise RuntimeError(f'{command}: {response}')

    def revision(self):
        self.send('revision')
        tag, digest = self.reply().split()
        require(tag == 'revision' and len(digest) == 64, 'invalid native revision reply')
        return digest

    def prepare(self, base, target):
        verified = Dataset.load(self.catalog, target.serialized, target.identity)
        self.command(f'prepare {base} {verified.identity} {bits(verified.read(GAIN))} {bits(verified.read(OFFSET))}')

    def activate(self):
        self.command('activate')

    def abort(self):
        self.command('abort')


def execute(native, recording_factory=None):
    catalog = catalog_fixture()
    initial = Dataset.create(catalog, {GAIN: 2., OFFSET: 1.})
    target = Dataset.create(catalog, {GAIN: 3., OFFSET: -2.})
    journal, observations = [], []
    with ExitStack() as stack:
        recording = stack.enter_context(recording_factory(catalog, initial, target)) if recording_factory else None
        process = stack.enter_context(subprocess.Popen([str(native)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                       text=True, bufsize=1))
        bank = Bank(process, catalog)

        def persist(entry):
            journal.append(entry)
            if recording is not None:
                recording.transition(entry)
        try:
            bank.prepare('0'*64, initial)
            bank.activate()
            service = LocalCalibration(catalog, initial, bank, authorize=lambda actor, *_: actor == 'engineer', journal=persist)
            seq = 0

            def frame(now, primary, pq, secondary, sq, epoch, selected, corrected, revision):
                nonlocal seq
                seq += 1
                bank.send(f'step {now} {bits(primary)} {pq} {bits(secondary)} {sq} {epoch}')
                rows, native_lines = [], []
                while True:
                    line = bank.reply()
                    if line == 'drained':
                        break
                    require(line.startswith('data '), line)
                    native_lines.append(line[5:])
                    body, digest = line[5:].split(';')
                    boot, *fields = body.split(',')
                    require(len(fields) == 16, 'native observation field count')
                    row = dict(zip(('node','core','task','domain','release','commit','dispatch_ns','generation','capture_drops','slot','bits','source_ns','source_seq','epoch','quality','type'), map(int, fields), strict=True))
                    row.update(boot=boot, revision=digest)
                    require((boot, row['node'], row['core'], row['task'], row['domain']) == ('10'+'00'*15, 1, 0, 9, 9), row)
                    require((row['release'],row['commit'],row['dispatch_ns'],row['generation'],row['capture_drops'],row['source_seq'],row['epoch'],digest) == (seq,seq,now,3,0,seq,epoch,revision.identity), row)
                    rows.append(row)
                require([r['slot'] for r in rows] == ([3,4,5] if selected else [3]), rows)
                require((rows[0]['bits'],rows[0]['quality'],rows[0]['source_ns'],rows[0]['type']) == (bits(primary),pq,now-2,10), rows)
                if selected:
                    q, ts = (1,now-2) if selected == 1 else (65,now-1)
                    require((rows[1]['bits'],rows[1]['quality'],rows[1]['source_ns'],rows[1]['type']) == (bits(corrected),q,ts,10), rows)
                    require((rows[2]['bits'],rows[2]['quality'],rows[2]['source_ns'],rows[2]['type']) == (selected,q,ts,5), rows)
                observations.extend(rows)
                if recording is not None:
                    recording.frame(tuple(native_lines), now)

            frame(10,2.,1,3.,1,1,1,5.,initial)
            try:
                service.stage(UUID(int=100),'viewer',initial.identity,target,11)
            except PermissionError:
                pass
            else:
                raise AssertionError('unauthorized stage accepted')
            require(bank.revision() == initial.identity, 'denied transaction changed bank')
            tx = service.stage(UUID(int=101),'engineer',initial.identity,target,12)
            service.prepare(tx,13)
            frame(20,2.,1,3.,1,1,1,5.,initial)
            service.abort(tx,21)
            frame(30,2.,1,3.,1,1,1,5.,initial)
            tx = service.stage(UUID(int=102),'engineer',initial.identity,target,31)
            service.prepare(tx,32)
            frame(40,2.,1,3.,1,1,1,5.,initial)
            service.activate_at_boundary(tx,45)
            require(bank.revision() == target.identity and service.active.identity == target.identity, 'activation readback')
            frame(50,2.,1,3.,1,1,1,4.,target)
            frame(60,2.,3,3.,1,1,2,7.,target)
            frame(70,2.,1,3.,1,1,2,7.,target)
            frame(80,2.,1,3.,1,1,1,4.,target)
            frame(90,float('nan'),1,3.,3,1,0,0.,target)
            frame(100,2.,5,3.,3,1,0,0.,target)
            frame(110,2.,17,3.,1,2,2,7.,target)
            bank.command('reset','reset 0')
            frame(120,0.,1,3.,1,2,1,-2.,target)
            rollback = service.stage_rollback(UUID(int=103),'engineer',initial.identity,121)
            service.prepare(rollback,122)
            service.activate_at_boundary(rollback,125)
            frame(130,2.,1,3.,1,2,1,5.,initial)
            require(bank.revision() == initial.identity, 'rollback readback')
            bank.command('close','terminal 0')
            require(process.wait(timeout=5) == 0, 'native exit')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
    checkpoints = [(0,initial.identity)] + [(e.time_ns,e.target) for e in journal if e.phase == 'COMMIT' and e.outcome == 'SUCCEEDED']
    require(checkpoints == [(0,initial.identity),(45,target.identity),(125,initial.identity)], checkpoints)
    history = CheckpointHistory(catalog, checkpoints, {d.identity:d.serialized for d in (initial,target)})
    for row in observations:
        require(history.at(row['dispatch_ns']).identity == row['revision'], row)
    require(any(e.actor == 'viewer' and e.outcome == 'REJECTED' for e in journal), 'missing denial evidence')
    require(any(e.phase == 'ABORT' and e.outcome == 'SUCCEEDED' for e in journal), 'missing abort evidence')
    return {'schema_version':1,'status':'PASS','scope':'authorized native Capture path, no MDF','catalog_sha256':catalog.sha256,
            'catalog':json.loads(catalog.export()), 'datasets':{d.identity:json.loads(d.serialized) for d in (initial,target)},
            'checkpoints':checkpoints,'journal':[dict(asdict(e),transaction=str(e.transaction)) for e in journal],
            'commits':len({r['commit'] for r in observations}), 'rows':len(observations),'observations':observations,
            'mdf_status':'BLOCKED','target_wcet_ns':None}



class CaptureAudit:
    """Exercise the live observation/event callbacks without an MDF dependency.

    This is an audit of actual callbacks, not a recorder or an MDF substitute.
    """
    def __init__(self):
        self.lines, self.events, self.order = [], [], []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        self.closed = True
        return False

    def transition(self, entry):
        self.events.append(dict(asdict(entry), transaction=str(entry.transaction)))
        self.order.append(entry.time_ns)

    def frame(self, lines, now):
        self.lines.extend(lines)
        self.order.append(now)

    def verify(self, result):
        require(self.closed and self.order == sorted(self.order), 'callback lifecycle or time order')
        require(self.events == result['journal'], 'callback journal differs')
        actual = []
        for line in self.lines:
            body, revision = line.split(';')
            boot, *fields = body.split(',')
            row = dict(zip(('node','core','task','domain','release','commit','dispatch_ns','generation','capture_drops','slot','bits','source_ns','source_seq','epoch','quality','type'), map(int, fields), strict=True))
            row.update(boot=boot, revision=revision)
            actual.append(row)
        require(actual == result['observations'], 'live native observation callback differs')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--audit-hooks', action='store_true')
    args = parser.parse_args()
    audit = CaptureAudit() if args.audit_hooks else None
    result = execute(args.native.resolve(), (lambda *_: audit) if audit is not None else None)
    if audit is not None:
        audit.verify(result)
    if args.output:
        args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(f"Authorized REG16 Capture PASS: {result['commits']} commits, {result['rows']} rows, {len(result['checkpoints'])} checkpoints; MDF not executed")


if __name__ == '__main__':
    main()
