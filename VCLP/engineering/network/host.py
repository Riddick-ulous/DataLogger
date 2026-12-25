"""Experimental loopback Virtual ECU service over the existing host owner."""

import argparse
import asyncio
import fcntl
from contextlib import ExitStack, asynccontextmanager, contextmanager
from dataclasses import asdict, is_dataclass
from hmac import compare_digest
import json
from pathlib import Path
import re
import signal
import subprocess
from time import monotonic_ns
from uuid import UUID, uuid4

from core.can.frame import CanFrame
from core.datasets.cdf import export_cdf, import_cdf
from core.diagnostics.core_samples import core_samples
from engineering.cli.__main__ import open_host
from engineering.cli.deployment import dispatch as deploy_dispatch, StaleGeneration
from engineering.common.native_deployment import EngineeringDeployment, NativeOwnerPipe
from engineering.common.session import EngineeringSession
from engineering.common.system_status import view
from engineering.findsys.registry import virtual_device
from engineering.network.can_observer import CanObserver
from engineering.network.discovery import DiscoveryEndpoint
from engineering.network.peer_domain import PEER_SOURCE, PeerDomain
from simulation.virtual_ecu.model import VirtualECU
from services.telemetry.profiles import Profiles
from services.calibration.named import NamedDatasets
from services.calibration.patch import revision_sets
from services.session.transfer import release, transfer

READS = frozenset({"catalog", "status", "history", "parameter", "record-status", "stim-status"})
WRITES = frozenset({"calibration-reconcile", "calibration-patch", "cell", "scalar", "calibration-rollback", "validate", "prepare", "activate", "abort", "outcome",
                    "record-start", "record-add-group", "record-stop-group", "record-renew",
                    "record-stop", "record-trigger", "record-release", "stim-start", "stim-stop"})
LIMIT = 64 * 1024
LEASE_NS = 60_000_000_000
MAX_INLINE_CDF = 24 * 1024


def json_value(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, bytes):
        return value.hex()
    raise TypeError("value has no host JSON representation")


def identify(device):
    return {"identity": str(device.identity), "boot": str(device.boot),
            "firmware": device.firmware, "generation": device.generation,
            "catalog_hash": device.catalog_hash, "capabilities": sorted(device.capabilities),
            "endpoint": list(device.endpoint)}


_PASSIVE_CLASSICAL = CanFrame(0x321, bytes.fromhex('0204000000000000'), 8)
_PASSIVE_FD = CanFrame(0x18DAF110, bytes(range(64)), 15, extended=True, fd=True, brs=True)


class HostService:
    def __init__(self, host, root, credentials, deployment=None, peer=None, *, command_clock=None, catalog=None):
        self.host, self.root, self.credentials = host, root, credentials
        self.deployment = deployment
        self.authored_staging = getattr(deployment, "validation_scope", None) is not None
        self.deployment_requests = asyncio.Lock()
        self.peer = peer
        self.peer_fault = None
        self.clients = 0
        self.frames = 0
        self.fault = None
        self.origin = monotonic_ns()
        self.command_clock = command_clock or (lambda: monotonic_ns() - self.origin)
        self.streaming = getattr(host, 'streaming', None)
        limits = {} if self.streaming is None else {
            'max_streams': self.streaming['telemetry_streams'],
            'max_channels': self.streaming['telemetry_channels'],
        }
        self.telemetry = Profiles(host.acquisition, host.measurement_ids, **limits)
        self.datasets = NamedDatasets(root / "datasets", host.service.catalog if catalog is None else catalog)

    def authorize(self, role, action, resource):
        if role not in self.credentials:
            return False
        return role == "operator" or action in {"read", "open", "subscribe", "status"}

    def hello(self, request):
        expected = request.get("expected")
        identity = identify(self.device)
        if expected != {key: identity[key] for key in ("identity", "boot", "firmware", "generation", "catalog_hash")}:
            raise ConnectionError("device changed or Catalog is incompatible")
        key = request.get("key")
        if not isinstance(key, str):
            raise PermissionError("Engineering credential required")
        for role, secret in self.credentials.items():
            if compare_digest(key.encode(), secret.encode()):
                return EngineeringSession(role, calibration=self.host.service, authorize=self.authorize)
        raise PermissionError("Engineering credential rejected")

    def status(self, session):
        session._check("read", "runtime")
        logging = self.host.call("record-status", {}, engineering=session)
        operating = "FAULT" if self.fault else ("RUNNING" if self.frames else "READY")
        link = ("UNAVAILABLE" if self.peer_fault else self.peer.link) if self.peer else None
        if operating == "RUNNING" and link == "UNAVAILABLE":
            operating = "DEGRADED"
        result = view(operating=operating, time=self.peer.time if self.peer and not self.peer_fault else None,
                      link=link)
        result["health"]["logging"] = logging["status"]
        metadata = getattr(self.host, "status_metadata", None)
        if metadata is not None:
            result["metadata"] = metadata()
        if self.deployment:
            deployment = self.deployment.system_status()
            result["domains"] = {"deployment": deployment["operating"]}
            result["health"]["deployment"] = deployment["health"]["deployment"]
        return result

    def diagnostics(self, session):
        session._check("read", "runtime")
        if self.fault is None:
            return self.host.core_diagnostics()
        return core_samples({}, self.host.tick)

    async def tick(self):
        project_interval = getattr(self.host, "tick_interval", None)
        interval = project_interval if project_interval is not None else .025
        while self.fault is None:
            try:
                now = monotonic_ns() - self.origin
                process = getattr(self.host, "process", None)
                if process is not None and process.autonomous_mode:
                    status = process.autonomous_status()
                    if status['faulted']:
                        raise RuntimeError(f"Autonomous native owner faulted: task {status['failed_task']} status {status['failed_status']}")
                    if not status['running']:
                        raise RuntimeError('Autonomous native owner stopped unexpectedly')
                    # The native owner is authoritative for application time.
                    # Service consumers once per management cycle without
                    # replacing that time with this loop's unrelated clock.
                    self.host.tick = status['logical_time_ns']
                    self.host.acquire(self.host.tick)
                elif project_interval is not None or self.host.can_observer is None:
                    self.host.call("frame", {}, now=now)
                else:
                    self.host.receive_can(0, _PASSIVE_CLASSICAL, now, now)
                    self.host.receive_can(1, _PASSIVE_FD, now, now, esi=True)
                if process is None or not process.autonomous_mode:
                    self.host.acquire(self.host.tick if project_interval is not None else now)
                self.frames += 1
                if self.peer and self.peer_fault is None:
                    try:
                        self.peer.advance(self.host.tick)
                    except (OSError, RuntimeError, ValueError) as error:
                        self.peer_fault = str(error)
                        self.peer.measured.acknowledge(self.peer.bridge, "5", "fault", self.host.tick)
            except (OSError, RuntimeError, ValueError) as error:
                self.fault = str(error)
                process = getattr(self.host, "process", None)
                if (project_interval is not None or process is not None and process.autonomous_mode) and self.host.writer:
                    self.host.writer.fail_input(error)
            if process is not None and process.autonomous_mode:
                await self._wait_for_publication_or_interval(interval)
            else:
                await asyncio.sleep(interval)

    async def client(self, reader, writer):
        if self.clients >= 8:
            writer.close()
            return
        self.clients += 1
        session = token = None
        download_snapshot = {}
        host = self.host
        try:
            while line := await asyncio.wait_for(reader.readline(), timeout=30):
                try:
                    request = json.loads(line)
                    command = request["command"]
                    if not isinstance(command, str):
                        raise ValueError("Engineering command must be a string")
                    if command == "identify":
                        result = identify(self.device)
                    elif command == "hello" and session is None:
                        session = self.hello(request)
                        token = host.acquisition.open(session.principal, expires_ns=host.tick + LEASE_NS,
                                                      now_ns=host.tick)
                        result = identify(self.device)
                    elif session is None:
                        raise PermissionError("HELLO required")
                    elif token not in host.acquisition.sessions:
                        raise ConnectionError("measurement session expired")
                    else:
                        host.acquisition.renew(token, expires_ns=host.tick + LEASE_NS, now_ns=host.tick)
                        if command in {'session-list', 'session-files', 'session-read', 'session-release'}:
                            session._check('read', 'recording')
                            result = await asyncio.to_thread(transfer, self.root / 'recordings', command, request,
                                                             download_snapshot,
                                                             active_writer=host.native_recording or host.writer)
                        elif self.authored_staging and command.startswith('deploy-'):
                            async with self.deployment_requests:
                                result = await asyncio.to_thread(self.dispatch, session, token, command, request)
                        elif command in {'deploy-active-bundle', 'deploy-artifact-read'}:
                            session._check('read', 'deployment')
                            if self.deployment is None:
                                raise RuntimeError('deployment owner unavailable')
                            result = await asyncio.to_thread(deploy_dispatch, self.deployment,
                                                             request | {'command': command[7:]})
                        else:
                            result = self.dispatch(session, token, command, request)
                    reply = {"result": result}
                except (ValueError, KeyError, TypeError, PermissionError, RuntimeError, OSError) as error:
                    code = ("STALE_GENERATION" if isinstance(error, StaleGeneration) else
                            "STALE_SESSION" if isinstance(error, ConnectionError) else
                            "ACCESS_DENIED" if isinstance(error, PermissionError) else
                            "SERVICE_STATE" if isinstance(error, RuntimeError) else "INVALID_REQUEST")
                    reply = {"error": {"code": code, "message": str(error)}}
                writer.write((json.dumps(reply, default=json_value) + "\n").encode())
                await asyncio.wait_for(writer.drain(), timeout=3)
        except (OSError, TimeoutError, ValueError):
            pass
        finally:
            await asyncio.to_thread(release, download_snapshot)
            self.telemetry.streams.pop(token, None)
            if token in host.acquisition.sessions:
                host.acquisition.close(token)
            try:
                self.sync_native_publications()
            except (RuntimeError, ValueError, OSError) as error:
                setattr(host, 'native_publication_fault', str(error))
            if session:
                host.cancel_stimulation(session)
                pending = host.service.pending if host.service else None
                if pending and not host.service.fault and pending.identity in session._transactions:
                    try:
                        session.abort(pending.identity, host.tick)
                    except (ValueError, RuntimeError, OSError):
                        host.service.fault = True
                session.close()
            self.clients -= 1
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    def calibration_context(self):
        return {'boot': str(self.device.boot), 'generation': self.device.generation,
                'catalog_hash': self.device.catalog_hash,
                'deployment_generation': (self.deployment.session.deployment().get('active_generation', 0)
                                          if self.deployment else 0)}

    def admit_measurement_subscription(self, depth):
        if self.streaming is None:
            return
        slots = cells = 0
        for token, (_, _, routes) in self.host.acquisition.sessions.items():
            if token in self.telemetry.streams or token in {self.host.subscription, self.host.recorder}:
                continue
            slots += len(routes)
            cells += sum(route.depth for route in routes.values())
        if (type(depth) is not int or slots >= self.streaming['measurement_slots']
                or cells + depth > self.streaming['measurement_cells']):
            raise ValueError('Measurement subscription budget exhausted')

    def sync_native_publications(self):
        updater = getattr(self.host, 'sync_native_publications', None)
        if updater is not None:
            updater()

    async def _wait_for_publication_or_interval(self, interval):
        receiver = getattr(self.host, 'native_publication_receiver', None)
        if receiver is None or receiver.fd < 0:
            await asyncio.sleep(interval)
            return
        fd = receiver.fd
        loop = asyncio.get_running_loop()
        ready = asyncio.Event()
        try:
            loop.add_reader(fd, ready.set)
        except (NotImplementedError, OSError, ValueError):
            await asyncio.sleep(interval)
            return
        try:
            try:
                await asyncio.wait_for(ready.wait(), timeout=interval)
            except TimeoutError:
                pass
        finally:
            loop.remove_reader(fd)

    def dispatch(self, session, token, command, request):
        host = self.host
        if host.service is None and not command.startswith('deploy-'):
            raise RuntimeError('No verified calibration and application owner is active')
        if command == 'calibration-revisions':
            session._check('read', 'calibration')
            active = host.service.active
            revision = host.service.history.get(request.get('base', active.identity))
            objects = request['objects']
            if (revision is None or not isinstance(objects, list) or not 1 <= len(objects) <= 128
                    or any(not isinstance(key, str) for key in objects)):
                raise ValueError('Invalid calibration snapshot revision query')
            writes, dependencies = revision_sets(host.service.catalog, revision, objects)
            return {'base': revision.identity, 'expected': {'objects': writes, 'dependencies': dependencies},
                    'context': self.calibration_context()}
        fences = session.calibration_fences
        transaction = request.get('tx')
        if command in {'prepare', 'validate', 'activate', 'calibration-reconcile'} and isinstance(transaction, str):
            canonical = str(UUID(transaction))
            if canonical in fences and fences[canonical] != self.calibration_context():
                raise StaleGeneration('Calibration deployment changed after staging')
        if command == 'calibration-patch' and ('expected' in request or 'context' in request):
            if not isinstance(transaction, str) or str(UUID(transaction)) != transaction:
                raise ValueError('Canonical transaction UUID required')
            if request.get('context') != self.calibration_context() or 'expected' not in request:
                raise StaleGeneration('Calibration boot, deployment or Catalog changed')
        if command == 'calibration-view':
            session._check('read', 'calibration')
            active = host.service.active
            key = request['object']
            descriptor = host.service.catalog.resolve(host.service.catalog.handle(key))
            binding = next((entry['token'] for entry in host.bank.bindings if entry['object_id'] == key), None)
            lookups = [trace for trace in host.latest_lookups.values() if trace['binding'] == binding]
            return {'descriptor': descriptor, 'revision': active.identity, 'value': active.read(key),
                    'fault': host.service.fault, 'lookups': lookups, 'trace_drops': host.trace_losses}
        if command == 'dataset-list':
            session._check('read', 'dataset')
            return {'working': host.service.active.identity, 'named': self.datasets.names(),
                    'history': tuple(host.service.history)}
        if command == 'dataset-freeze':
            session._check('stage', 'dataset')
            active = host.service.active
            if request['base'] != active.identity or host.service.fault:
                raise ValueError('Working calibration changed or requires reconciliation')
            self.datasets.freeze(request['name'], active)
            return active.identity
        if command in {'dataset-export-cdf', 'dataset-import-cdf'}:
            active = host.service.active
            catalog = host.service.catalog
            if command == 'dataset-export-cdf':
                session._check('read', 'dataset')
                revision = (active if request['target'] == 'working' else
                            self.datasets.load(request['target'], host.service.history))
                content = export_cdf(catalog, revision)
                if len(content) > MAX_INLINE_CDF:
                    raise ValueError('CDF exceeds the admitted inline Engineering transfer')
                return {'revision': revision.identity, 'hex': content.hex()}
            session._check('stage', 'dataset')
            if request['base'] != active.identity or host.service.fault:
                raise ValueError('Working calibration changed or requires reconciliation')
            payload = request['hex']
            if not isinstance(payload, str) or len(payload) > 2 * MAX_INLINE_CDF:
                raise ValueError('CDF exceeds the admitted inline Engineering transfer')
            revision = import_cdf(catalog, bytes.fromhex(payload), max_bytes=MAX_INLINE_CDF)
            if json.loads(revision.serialized)['parameters'].keys() != json.loads(active.serialized)['parameters'].keys():
                raise ValueError('CDF does not cover the active deployment parameter set')
            self.datasets.freeze(request['name'], revision)
            return {'revision': revision.identity, 'working': active.identity}
        if command in ('dataset-compare', 'dataset-restore', 'dataset-merge'):
            session._check('read', 'dataset')
            active = host.service.active
            if request['base'] != active.identity or host.service.fault:
                raise ValueError('Working calibration changed or requires reconciliation')
            def resolve(name):
                return self.datasets.load(request[name], host.service.history)
            if command == 'dataset-compare':
                target = resolve('target')
                return {'working': active.identity, 'target': target.identity, 'changes': session.compare(target)}
            if command == 'dataset-merge':
                target, conflicts = session.merge_datasets(resolve('ancestor'), active, resolve('target'))
                if conflicts or 'tx' not in request:
                    return {'conflicts': conflicts, 'target': target.identity if target else None,
                            'changes': session.compare(target) if target else {}}
            else:
                target = resolve('target')
            identity = UUID(request['tx'])
            context = self.calibration_context()
            session.stage(identity, active.identity, target, host.tick)
            fences.setdefault(str(identity), context)
            return {'target': target.identity, 'conflicts': []}
        if command == "system-status":
            return self.status(session)
        if command.startswith("deploy-"):
            if self.deployment is None:
                raise RuntimeError("deployment owner unavailable")
            operation = command.removeprefix("deploy-")
            reads = {"status", "readback", "resource-admission", "active-bundle", "artifact-read"}
            session._check("read" if operation in reads else "deploy", "deployment")
            if self.authored_staging and operation not in {"stage", "upload", "validate", "status"}:
                raise RuntimeError("Authored execution admission is unavailable")
            return deploy_dispatch(self.deployment, request | {"command": operation})
        if command == "can-observe":
            session._check("read", "measurement")
            if getattr(host, "can_observer", None) is None:
                raise RuntimeError("Raw CAN observation unavailable for this profile")
            return host.can_observer.read(request.get("after", 0), request.get("bus"), request.get("identifier"))
        if command == "diagnostics":
            if request.get('scope') == 'authored':
                session._check('read', 'runtime')
                provider = getattr(host, 'authored_diagnostics', None)
                if provider is None:
                    raise RuntimeError('Authored SIL diagnostics unavailable')
                return provider.snapshot()
            return self.diagnostics(session)
        if command == "peer-fault":
            session._check("fault", "peer")
            if self.peer is None or self.peer_fault:
                raise RuntimeError("peer fault profile unavailable")
            self.peer.fault(request["fault"])
            return {"scheduled": True}
        if command == 'telemetry-attach':
            session._check('subscribe', 'telemetry')
            result = self.telemetry.attach(token, request['objects'], request.get('interval_ns', 0))
            try:
                self.sync_native_publications()
            except BaseException:
                self.telemetry.detach(token)
                self.sync_native_publications()
                raise
            return result
        if command == 'telemetry-poll':
            session._check('read', 'telemetry')
            return self.telemetry.poll(token, host.tick)
        if command in {"subscribe", "measure"}:
            if token in self.telemetry.streams:
                raise ValueError('Telemetry session owns a fixed profile')
            source_name = request.get("source", "Signal.Value1")
            object_id = request.get("object_id")
            if source_name == "peer-group" and self.peer:
                if object_id is not None:
                    raise ValueError("choose a measurement UUID or a peer source")
                source = PEER_SOURCE
            elif object_id is not None:
                if "source" in request or not isinstance(object_id, str) or object_id not in host.measurement_ids:
                    raise ValueError("unadmitted Catalog measurement source")
                source = host.measurement_ids[object_id]
            elif source_name == "Signal.Value1":
                source = host.observation
            else:
                raise ValueError("unadmitted measurement source")
        if command == "subscribe":
            depth = request.get("depth", 8)
            self.admit_measurement_subscription(depth)
            host.acquisition.subscribe(token, source, interval_ns=request.get("interval_ns", 0), depth=depth)
            try:
                self.sync_native_publications()
            except BaseException:
                host.acquisition.unsubscribe(token, source)
                self.sync_native_publications()
                raise
            return {"object_id": object_id} if object_id is not None else {"source": source_name}
        if command == "measure":
            session._check("read", "measurement")
            rows, drops = host.acquisition.drain(token, source, now_ns=host.tick)
            return {"samples": [row for _, row in rows], "dropped": drops}
        authored_rx = command == 'can-frame' and getattr(host, 'variable_rx', False)
        if command not in READS | WRITES and not authored_rx:
            raise ValueError("unsupported Engineering command")
        if "time_ns" in request:
            raise ValueError("remote commands use the owner clock")
        if command == "record-start":
            session._check('record', 'capture')
            name = request["name"]
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
                raise ValueError("invalid recording name")
            backend = request.get('backend', 'python')
            python_options = {'logging_table', 'retention', 'trigger_rules', 'record_lookups'}
            native_options = {'objects', 'profile', 'raw_can', 'can_segment_rows', 'fifo_bytes',
                              'block_count', 'segment_rows', 'online_events', 'event_capacity',
                              'diagnostics', 'diagnostic_segment_rows', 'lease_ns', 'interval_ns',
                              'periodic', 'phase_ns', 'logging_table',
                              'raw_can_max_frames_per_second'}
            allowed = {'command', 'name', 'backend'} | (native_options if backend == 'native' else python_options)
            if backend not in ('python', 'native') or set(request) - allowed:
                raise ValueError('record-start contains unknown or incompatible options')
            if backend == 'native':
                if 'logging_table' in request:
                    if set(request) & {'objects', 'profile', 'periodic', 'interval_ns', 'phase_ns'}:
                        raise ValueError('native Logging Table cannot be combined with direct capture options')
                else:
                    profile, periodic = request.get('profile', 'A'), request.get('periodic', False)
                    phase = request.get('phase_ns', 0)
                    if not ((profile == 'A' and periodic is False and phase == 0) or
                            (profile == 'B' and periodic is True)):
                        raise ValueError('native recording requires coherent Profile A or periodic Profile B')
            path = self.root / "recordings" / name
            if path.exists() or path.is_symlink():
                raise ValueError("recording name already exists")
            options = native_options if backend == 'native' else python_options
            request = {'path': str(path), 'backend': backend,
                       **{key: request[key] for key in options if key in request}}
            if backend == 'native' and 'logging_table' not in request:
                request.setdefault('profile', 'A')
        elif command == 'record-add-group':
            session._check('record', 'capture')
            group = request.get('group')
            native_options = {'objects', 'interval_ns', 'phase_ns', 'fifo_bytes', 'block_count',
                              'segment_rows', 'event_capacity', 'lease_ns'}
            if (type(group) is not int or not 1 <= group <= 3 or
                    set(request) - ({'command', 'group'} | native_options)):
                raise ValueError('invalid native recording group request')
            options = {key: request[key] for key in native_options if key in request}
            options.update(profile='B', periodic=True)
            return host.call('record-add-group', {'group': group, **options},
                             now=self.command_clock(), engineering=session)
        elif command == 'record-stop-group':
            session._check('record', 'capture')
            group = request.get('group')
            if type(group) is not int or not 1 <= group <= 3 or set(request) - {'command', 'group'}:
                raise ValueError('invalid native recording group stop request')
            return host.call(command, {'group': group}, now=self.command_clock(), engineering=session)
        elif command == 'record-renew':
            session._check('record', 'capture')
            allowed = {'command', 'lease_ns', 'group'}
            group = request.get('group')
            if set(request) - allowed or ('group' in request and
                    (type(group) is not int or not 1 <= group <= 3)):
                raise ValueError('invalid native recording renewal request')
            return host.call(command, {'lease_ns': request.get('lease_ns'), 'group': group},
                             now=self.command_clock(), engineering=session)
        if command in {'calibration-patch', 'cell', 'scalar', 'calibration-rollback'}:
            context = self.calibration_context()
            identity = str(UUID(transaction))
            result = host.call(command, request, now=self.command_clock(), engineering=session)
            fences.setdefault(identity, context)
            return result
        now = host.ingress_time() if authored_rx and host.independent_rx else self.command_clock()
        return host.call(command, request, now=now, engineering=session)


@asynccontextmanager
async def listen_loopback(service, model, *, firmware, generation, catalog_hash, capabilities, port=0, node=1):
    server = await asyncio.start_server(service.client, "127.0.0.1", port, limit=LIMIT)
    endpoint = server.sockets[0].getsockname()
    async with server:
        service.device = virtual_device(model, node, firmware=firmware, generation=generation,
                                        catalog_hash=catalog_hash, capabilities=capabilities, endpoint=endpoint)
        discovery, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: DiscoveryEndpoint(lambda: identify(service.device)), local_addr=endpoint)
        try:
            yield endpoint
        finally:
            discovery.close()


@contextmanager
def open_deployment(args):
    with subprocess.Popen([args.build / "vclp_native_deployment_owner"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, bufsize=1) as process:
        try:
            root = args.root / "deployment"
            root.mkdir(exist_ok=True)
            profile = json.loads(args.deployment_profile.read_bytes())
            yield EngineeringDeployment(root, profile, NativeOwnerPipe(process.stdin, process.stdout),
                                        "operator", lambda principal, *_: principal == "operator")
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


async def run(args, credentials):
    args.root.mkdir(parents=True, exist_ok=True)
    (args.root / "recordings").mkdir(exist_ok=True)
    model = VirtualECU(args.seed)
    model.boot()
    model.nodes[1].boot_id = uuid4().hex
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    with ExitStack() as owners:
        def authorize(role, action, _):
            return role == "operator" or (role == "reader" and action in {"read", "open", "subscribe", "status"})

        if args.trusted_local_project:
            from engineering.network.project_host import open_project_device

            host = owners.enter_context(open_project_device(args.trusted_local_project, args.root / "calibration.journal",
                                                            authorize, bytes.fromhex(args.project_rx_payload),
                                                            args.project_variable_rx, args.project_startup_dataset,
                                                            args.project_native_writer, args.project_native_can_writer,
                                                            autonomous=args.project_autonomous))
            model.nodes[1].boot_id = host.boot
        else:
            host = owners.enter_context(open_host(args.build, args.root / "calibration.journal", model.nodes[1].boot_id,
                       "operator", authorize=authorize,
                       extra_sources=(PEER_SOURCE,) if args.peer_demo else (), stimulation=args.enable_stimulation))
        deployment = owners.enter_context(open_deployment(args)) if args.deployment_profile else None
        if args.authored_project_staging:
            from engineering.network.project_staging import ProjectStaging

            project_root = args.root / 'authored-staging'
            project_root.mkdir(mode=0o700, exist_ok=True)
            lock = owners.enter_context((project_root / 'owner.lock').open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            deployment = ProjectStaging(project_root, authorize)
        peer = None
        if args.peer_demo:
            peer_process = owners.enter_context(subprocess.Popen(
                [args.build / "vclp_virtual_runtime", "--peer-group"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, bufsize=1))
            peer = PeerDomain(peer_process, host.acquisition, host.bank.catalog.sha256, args.seed)
            owners.callback(peer.close)
        service = HostService(host, args.root, credentials, deployment, peer,
                              command_clock=(lambda: host.tick) if args.trusted_local_project else None)
        authored_record = (host.bank.configuration.get('operation', {}).get('auto_record')
                           if args.trusted_local_project else None)
        if authored_record and not args.project_recording:
            options = {key: value for key, value in authored_record.items() if key != 'prefix'}
            name = f"{authored_record['prefix']}-{host.boot}"
            service.dispatch(host.engineering, None, "record-start", {"name": name, **options})
        if args.project_recording:
            options = {}
            if args.project_recording_profile:
                with args.project_recording_profile.open("rb") as profile_file:
                    profile = profile_file.read(64 * 1024 + 1)
                if len(profile) > 64 * 1024:
                    raise ValueError("Local authored recording profile exceeds the size limit")
                options = json.loads(profile)
                if (not isinstance(options, dict) or
                        not options.keys() <= {"retention", "trigger_rules"}):
                    raise ValueError("Invalid local authored recording profile")
            service.dispatch(host.engineering, None, "record-start", {"name": args.project_recording, **options})
        capabilities = {"measurement", "calibration", "recording", "diagnostics"}
        if args.passive_can_demo or args.trusted_local_project:
            if host.can_observer is None:
                host.can_observer = CanObserver()
            capabilities.add("passive-can-observation")
        if args.project_variable_rx:
            capabilities.add("authored-variable-can-rx")
        if peer:
            capabilities.add("sil-peer-group")
        if args.authored_project_staging:
            capabilities.add("authored-project-staging")
        elif deployment is not None:
            capabilities.add("prelinked-deployment")
        async with listen_loopback(service, model, firmware="VCLP-SIL/1", generation=host.acquisition.incarnation[1],
                                   catalog_hash=host.bank.catalog.sha256, capabilities=capabilities, port=args.port):
            print(json.dumps(identify(service.device)), flush=True)
            ticker = asyncio.create_task(service.tick())
            try:
                await stop.wait()
            finally:
                ticker.cancel()
                await asyncio.gather(ticker, return_exceptions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--build", type=Path, default=Path("build/host"))
    parser.add_argument("--deployment-profile", type=Path)
    parser.add_argument("--authored-project-staging", action="store_true",
                        help="admit bounded authored Host uploads for metadata validation only")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--enable-stimulation", action="store_true")
    parser.add_argument("--peer-demo", action="store_true")
    parser.add_argument("--passive-can-demo", action="store_true",
                        help="observe simulated RX traffic only, with no CAN transmit commands")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trusted-local-project", type=Path,
                        help="boot an explicitly trusted local Host manifest")
    parser.add_argument("--project-rx-payload", help="hexadecimal startup stimulus for the primary authored RX route")
    parser.add_argument("--project-startup-dataset", metavar="NAME|bundle",
                        help="select an initial Dataset or require an exact recovered revision")
    parser.add_argument("--project-recording", metavar="NAME",
                        help="begin a new recording with the authored Logging Table before serving clients")
    parser.add_argument("--project-recording-profile", type=Path,
                        help="local startup recording retention and trigger settings")
    parser.add_argument("--project-variable-rx", action="store_true",
                        help="use startup payload once and accept admitted loopback CAN RX frames")
    parser.add_argument("--project-native-writer", type=Path,
                        help="opt in to experimental native MDF Profile A capture for authored projects")
    parser.add_argument("--project-native-can-writer", type=Path,
                        help="optional bounded native Raw CAN writer for authored project recording")
    parser.add_argument("--project-autonomous", action="store_true",
                        help="run the trusted local authored native owner on its own monotonic clock")
    args = parser.parse_args()
    if args.project_recording_profile and not args.project_recording:
        parser.error("--project-recording-profile requires --project-recording")
    if args.authored_project_staging and args.deployment_profile:
        parser.error("Choose either authored project staging or prelinked deployment")
    if args.trusted_local_project:
        if not args.project_rx_payload or args.deployment_profile or args.peer_demo or args.passive_can_demo or args.enable_stimulation:
            parser.error("Choose a project RX payload and use the local project owner on its own")
    elif (args.project_rx_payload or args.project_variable_rx or args.project_recording or args.project_autonomous or
          args.project_startup_dataset or args.project_native_writer or args.project_native_can_writer):
        parser.error("Authored project options require --trusted-local-project")
    credentials = json.loads(args.credentials.read_bytes())
    if (not isinstance(credentials, dict) or set(credentials) != {"operator", "reader"}
            or any(not isinstance(key, str) or len(key) < 24 for key in credentials.values())
            or len(set(credentials.values())) != 2):
        parser.error("two distinct local credentials of at least 24 characters are required")
    asyncio.run(run(args, credentials))


if __name__ == "__main__":
    main()
