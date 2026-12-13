"""Use the existing loopback Engineering protocol on the Reference SIL owner strand."""
import asyncio
from contextlib import contextmanager
from secrets import token_urlsafe
from uuid import UUID

from engineering.network.client import Client
from engineering.network.discovery import probe
from engineering.network.host import HostService, listen_loopback


class ReferenceControls:
    def __init__(self, calibration, acquisition, sources, start_recording, selections):
        self.service, self.acquisition, self.measurement_ids = calibration, acquisition, sources
        self.start_recording, self.selections = start_recording, selections
        self.capture = None
        self.tick = 0

    @property
    def writer(self):
        return self.capture.writer if self.capture else None

    def cancel_stimulation(self, session):
        for selection in self.selections:
            selection.disable(session)

    def call(self, cmd, request, *, now=None, engineering):
        if cmd == 'catalog':
            return engineering.catalog()
        if cmd == 'status':
            return engineering.status()
        if cmd == 'record-status':
            engineering._check('read', 'recording')
            if self.capture and self.writer.closed:
                return self.capture.report
            return {'status': 'IDLE' if not self.writer else 'INCOMPLETE' if self.writer.failure else 'OPEN'}
        if cmd == 'record-start':
            engineering._check('start', 'recording')
            if self.capture or set(request) != {'path'}:
                raise ValueError('Reference recording uses its admitted package profile')
            self.capture = self.start_recording(request['path'])
            return self.call('record-status', {}, engineering=engineering)
        if cmd == 'record-stop' and self.capture and not self.writer.closed:
            engineering._check('stop', 'recording')
            self.capture.flush(self.tick)
            return self.capture.close()
        if cmd == 'scalar':
            return str(engineering.stage_scalar(UUID(request['tx']), request['base'],
                                                request['object'], request['value'], now))
        if cmd == 'prepare':
            return engineering.prepare(UUID(request['tx']), now)
        if cmd == 'activate' and self.capture:
            self.capture.activate(engineering, UUID(request['tx']), self.service.runtime, now)
            return engineering.outcome(UUID(request['tx']))
        raise ValueError('Command unavailable for the Reference SIL profile')


@contextmanager
def remote_engineering(controls, root, model, deployment, generation):
    credentials = {role: token_urlsafe(24) for role in ('operator', 'reader')}
    service = HostService(controls, root, credentials, deployment, command_clock=lambda: controls.tick)
    loop = asyncio.new_event_loop()
    listener = listen_loopback(service, model, firmware='VCLP-SIL/reference', generation=generation,
                               catalog_hash=controls.service.catalog.sha256,
                               capabilities={'measurement', 'calibration', 'recording', 'prelinked-deployment'})
    endpoint = loop.run_until_complete(listener.__aenter__())
    try:
        yield loop, endpoint, credentials, service
    finally:
        loop.run_until_complete(listener.__aexit__(None, None, None))
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            async def close_clients():
                await asyncio.gather(*pending, return_exceptions=True)
            loop.run_until_complete(close_clients())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()


def connect(endpoint, credentials, role):
    device = probe(endpoint)
    client = Client(endpoint)
    try:
        client.hello(device, credentials[role])
    except BaseException:
        client.__exit__()
        raise
    return client, device
