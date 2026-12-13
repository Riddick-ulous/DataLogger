"""Reproducible, bounded host scenario using the native Virtual ECU application."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from struct import unpack
from uuid import UUID

from core.can.dbc_tx import compile_tx
from engineering.cli.__main__ import open_host
from engineering.common.session import EngineeringSession
from services.telemetry.profiles import Profiles
from simulation.transports.virtual_can import BusProfile, VirtualCan
from simulation.virtual_ecu.model import VirtualECU


OUTPUT, INPUT, GAIN = (str(UUID(int=n)) for n in (2, 1, 3))
STEP_NS = 10_000_000
_FEEDBACK = '''BO_ 802 Derived: 8 ECU
 SG_ Result : 0|16@1- (0.25,0) [-8192|8191] "" Restbus
'''


def run(build, root, seed):
    root.mkdir(exist_ok=True, parents=True)
    ecu = VirtualECU(seed)
    ecu.boot()
    fixtures = Path(__file__).parents[2] / 'tests/runtime/dbc'
    original = (compile_tx((fixtures / 'bus0.dbc').read_text(), 'Intel'),
                compile_tx((fixtures / 'bus1.dbc').read_text(), 'Motorola'))
    feedback = compile_tx(_FEEDBACK, 'Derived', fd=True, brs=True)
    transport = VirtualCan(seed, [BusProfile(1_000_000, 4_000_000, 4, delay_ns=100),
                                  BusProfile(1_000_000, 4_000_000, 4)],
                           {(0, original[0].identifier, False): 'restbus',
                            (1, original[1].identifier, False): 'restbus',
                            (1, feedback.identifier, False): 'native-publication-adapter'})
    trace, observed = [], []

    def authorize(actor, action, _):
        return actor in {'engineer-a', 'engineer-b'} or action in {'open', 'read', 'subscribe', 'status'}

    with open_host(build, root / 'calibration.jsonl', ecu.nodes[1].boot_id, 'engineer-a',
                   authorize=authorize, stimulation=True) as host:
        host.sil_transport = transport
        other = EngineeringSession('engineer-b', calibration=host.service, authorize=authorize)
        reader = host.acquisition.open('observer', expires_ns=10*STEP_NS, now_ns=0)
        host.acquisition.subscribe(reader, host.observation, interval_ns=0, depth=4)
        relay = Profiles(host.acquisition, host.measurement_ids)
        telemetry = host.acquisition.open('relay', expires_ns=10*STEP_NS, now_ns=0)
        relay.attach(telemetry, [OUTPUT], 0)
        host.call('record-start', {'path': str(root / 'run'), 'logging_table': {
            'schema': 1, 'generation': 1,
            'selections': [{'object_id': OUTPUT, 'mode': 'source_event', 'interval_ns': 4_000_000}]}}, now=0)

        def release(when, value, bus=0):
            trace.extend(transport.advance(when))
            fields = {'Value': value} if bus else {'Multiplex': 2, 'Value': value}
            trace.append(transport.submit(bus, 'restbus', original[bus].encode(fields), when, when + STEP_NS))
            for event in transport.advance(when + STEP_NS // 2):
                trace.append(event)
                if event.rx != 'RX_DELIVERED':
                    continue
                request = event.request
                if request.owner == 'native-publication-adapter':
                    host.receive_can(1, request.frame, event.started_ns, event.time_ns, tx=True)
                    continue
                disposition, row = host.receive_can(event.bus, request.frame, event.started_ns, event.time_ns)
                if disposition or row is None:
                    raise RuntimeError('Native application did not commit the admitted SIL input')
                measurement, lost = host.acquisition.drain(reader, host.observation, now_ns=host.tick)
                relayed = relay.poll(telemetry, host.tick)['observations'][OUTPUT]
                if lost or relayed['dropped'] or [value for _, value in measurement] != relayed['samples']:
                    raise RuntimeError('Connected clients observed different native commits')
                value, = unpack('<d', row.bits.to_bytes(8, 'little'))
                observed.append({'value': value, 'commit': row.commit, 'source_ns': row.source_ns,
                                 'quality': row.quality, 'revision': row.parameter_revision.hex(),
                                 'input': asdict(row.input_origin)})
                trace.append(transport.submit(1, 'native-publication-adapter', feedback.encode({'Result': value}),
                                              event.time_ns, event.time_ns + STEP_NS))

        release(0, 2)
        initial = host.service.active.identity
        tx = str(UUID(int=100))
        host.call('scalar', {'tx': tx, 'base': initial, 'object': GAIN, 'value': 3.0}, now=STEP_NS)
        host.call('prepare', {'tx': tx}, now=STEP_NS)
        host.call('activate', {'tx': tx}, now=STEP_NS)
        active = host.service.active.identity
        host.call('stim-start', {'object': INPUT, 'priority': 10, 'ttl_ns': 9*STEP_NS,
                                 'points': [[0, 1.0]]}, now=STEP_NS)
        release(STEP_NS, 4)
        host.call('stim-start', {'object': INPUT, 'priority': 20, 'ttl_ns': 2*STEP_NS,
                                 'points': [[0, 3.0], [STEP_NS // 2, 2.5]]}, now=2*STEP_NS, engineering=other)
        release(2*STEP_NS, 4, bus=1)
        release(3*STEP_NS, 4)
        release(4*STEP_NS, 4, bus=1)
        host.call('stim-stop', {'object': INPUT}, now=5*STEP_NS)
        release(5*STEP_NS, 4)
        transport.schedule_bus_state(0, 6*STEP_NS, off=True)
        transport.schedule_bus_state(0, 7*STEP_NS, off=False)
        for event in transport.advance(8*STEP_NS):
            trace.append(event)
            host.record_sil_bus_transition(event)
        report = host.call('record-stop', {}, now=10**9)
        if report['status'] != 'COMPLETE':
            raise RuntimeError(f"SIL recording incomplete: {report}")
    return {'seed': seed, 'boot': ecu.nodes[1].boot_id, 'initial_revision': initial, 'active_revision': active,
            'observations': observed, 'bus_diagnostics': transport.diagnostics(),
            'trace': [asdict(event) for event in trace]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, default=Path('build/host'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    print(json.dumps(run(args.build, args.root, args.seed), indent=2, default=lambda raw: raw.hex()))


if __name__ == '__main__':
    main()
