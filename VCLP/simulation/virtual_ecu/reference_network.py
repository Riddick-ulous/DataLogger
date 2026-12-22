"""Use the existing loopback Engineering protocol on the Reference SIL owner strand."""
import asyncio
from contextlib import contextmanager
from secrets import token_urlsafe
from uuid import UUID

from core.diagnostics.core_samples import core_samples
from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe
from engineering.network.host import HostService, listen_loopback


class ReferenceControls:
    def __init__(self, acquisition, sources, start_recording, selections):
        self.service, self.acquisition, self.measurement_ids = None, acquisition, sources
        self.start_recording, self.selections = start_recording, selections
        self.capture = None
        self.tick = 0
        self.providers = {}
        self.deployment_status = None
        self.stimulation = None
        self.authored_diagnostics = None

    @property
    def writer(self):
        return self.capture.writer if self.capture else None

    def cancel_stimulation(self, session):
        if self.stimulation is not None:
            self.stimulation.disconnect(session)
        for selection in self.selections:
            selection.disable(session)

    def core_diagnostics(self):
        return core_samples(self.providers, self.tick)

    def call(self, cmd, request, *, now=None, engineering):
        if cmd in {'scalar', 'prepare', 'activate'} and (self.deployment_status is None or
                self.deployment_status()['state'] != 'COMMITTED'):
            raise RuntimeError('Calibration requires a verified Reference deployment')
        if cmd in {'stim-start', 'stim-stop', 'stim-status'} and self.stimulation is not None:
            identity = request['object']
            engineering._check('read' if cmd == 'stim-status' else 'stimulate', identity)
            if cmd == 'stim-start':
                source = self.stimulation.enable(engineering, identity, self.tick, priority=request['priority'],
                                                 ttl_ns=request['ttl_ns'], points=request['points'],
                                                 linear=request.get('linear', False))
                return {'source_id': source}
            if cmd == 'stim-stop':
                return {'cancelled': self.stimulation.disable(engineering, identity)}
            selected = self.stimulation.selected(engineering, identity, self.tick)
            return {'source_id': selected[0] if selected else None}
        if cmd == 'catalog':
            return engineering.catalog_search(request.get('filter', ''),
                                              parameters_only=request.get('parameters_only', False))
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
def remote_engineering(controls, root, model, deployment, catalog, generation):
    credentials = {role: token_urlsafe(24) for role in ('operator', 'reader')}
    service = HostService(controls, root, credentials, deployment, command_clock=lambda: controls.tick, catalog=catalog)
    controls.deployment_status = deployment.session.deployment if deployment else None
    loop = asyncio.new_event_loop()
    capabilities = {'measurement', 'telemetry'}
    if getattr(deployment, 'validation_scope', None):
        capabilities.add('authored-staging')
    elif deployment:
        capabilities.update(('calibration', 'recording', 'prelinked-deployment'))
    listener = listen_loopback(service, model, firmware='VCLP-SIL/1', generation=generation,
                               catalog_hash=catalog.sha256, node=0,
                               capabilities=capabilities)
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


def deploy(endpoint, credentials, package):
    """Stage through the real loopback owner, disconnect, resume and activate."""
    manifest = package.raw.decode()
    digest = package.manifest.catalog
    previous, _ = connect(endpoint, credentials, 'operator')
    with previous:
        previous.call('deploy-upload', manifest=manifest, digest=digest, offset=0,
                      hex=package.blobs[digest][:16].hex())
    client, _ = connect(endpoint, credentials, 'operator')
    with client:
        progress = client.call('deploy-stage', manifest=manifest)
        if progress[digest]['received'] != 16:
            raise RuntimeError('Deployment upload resume did not retain the verified offset')
        stage_bundle(client, package, manifest, progress=progress)
        client.call('deploy-validate', manifest=manifest)
        try:
            client.call('deploy-activate', manifest=manifest, expected_generation=1)
        except RemoteError as error:
            if error.code != 'STALE_GENERATION':
                raise
        else:
            raise RuntimeError('An unexpected deployment generation was accepted')
        state = client.call('deploy-activate', manifest=manifest, expected_generation=0)['status']
    return state


def stage_bundle(client, package, manifest, *, progress=None):
    if progress is None:
        progress = client.call('deploy-stage', manifest=manifest)
    for digest, status in progress.items():
        blob = package.blobs[digest]
        for offset in range(status['received'], len(blob), 24*1024):
            client.call('deploy-upload', manifest=manifest, digest=digest, offset=offset,
                        hex=blob[offset:offset + 24*1024].hex())
