"""Experimental loopback Virtual ECU service over the existing host owner."""

import argparse
import asyncio
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, is_dataclass
from hmac import compare_digest
import json
from pathlib import Path
import re
import signal
import subprocess
from time import monotonic_ns
from uuid import uuid4

from core.diagnostics.core_samples import core_samples
from engineering.cli.__main__ import open_host
from engineering.cli.deployment import dispatch as deploy_dispatch, StaleGeneration
from engineering.common.native_deployment import EngineeringDeployment, NativeOwnerPipe
from engineering.common.session import EngineeringSession
from engineering.common.system_status import view
from engineering.findsys.registry import virtual_device
from engineering.network.discovery import DiscoveryEndpoint
from simulation.virtual_ecu.model import VirtualECU

READS = frozenset({"catalog", "status", "history", "parameter", "record-status",
                   "active-cell", "operating-point"})
WRITES = frozenset({"cell", "validate", "prepare", "activate", "abort", "outcome",
                    "record-start", "record-stop"})
LIMIT = 64 * 1024
LEASE_NS = 60_000_000_000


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


class HostService:
    def __init__(self, host, root, credentials, deployment=None):
        self.host, self.root, self.credentials = host, root, credentials
        self.deployment = deployment
        self.clients = 0
        self.frames = 0
        self.fault = None
        self.origin = monotonic_ns()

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
        result = view(operating="FAULT" if self.fault else ("RUNNING" if self.frames else "READY"))
        result["health"]["logging"] = logging["status"]
        if self.deployment:
            deployment = self.deployment.system_status()
            result["domains"] = {"deployment": deployment["operating"]}
            result["health"]["deployment"] = deployment["health"]["deployment"]
        return result

    def diagnostics(self, session):
        session._check("read", "runtime")
        providers = {}
        if self.fault is None:
            self.host.bank.send("20")
            tag, *rx = self.host.bank.reply().split()
            if tag != "core" or len(rx) != 4:
                raise RuntimeError("native CAN counter provider unavailable")
            providers = {f"System.Can.{bus}.Rx": (int(count), self.host.tick)
                         for bus, count in enumerate(rx)}
        return core_samples(providers, self.host.tick)

    async def tick(self):
        while self.fault is None:
            try:
                now = monotonic_ns() - self.origin
                self.host.call("frame", {}, now=now)
                self.host.acquire(now)
                self.frames += 1
            except (OSError, RuntimeError, ValueError) as error:
                self.fault = str(error)
            await asyncio.sleep(.025)

    async def client(self, reader, writer):
        if self.clients >= 8:
            writer.close()
            return
        self.clients += 1
        session = token = None
        host = self.host
        try:
            while line := await asyncio.wait_for(reader.readline(), timeout=30):
                try:
                    request = json.loads(line)
                    command = request["command"]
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
            if token in host.acquisition.sessions:
                host.acquisition.close(token)
            if session:
                session.close()
            self.clients -= 1
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    def dispatch(self, session, token, command, request):
        host = self.host
        if command == "system-status":
            return self.status(session)
        if command.startswith("deploy-"):
            if self.deployment is None:
                raise RuntimeError("deployment owner unavailable")
            operation = command.removeprefix("deploy-")
            session._check("read" if operation in {"status", "readback"} else "deploy", "deployment")
            return deploy_dispatch(self.deployment, request | {"command": operation})
        if command == "diagnostics":
            return self.diagnostics(session)
        if command == "subscribe":
            host.acquisition.subscribe(token, host.observation,
                                       interval_ns=request.get("interval_ns", 0), depth=request.get("depth", 8))
            return {"source": "Signal.Value1"}
        if command == "measure":
            session._check("read", "measurement")
            rows, drops = host.acquisition.drain(token, host.observation, now_ns=host.tick)
            return {"samples": [row for _, row in rows], "dropped": drops}
        if command in {"active-cell", "operating-point"}:
            raise ValueError("remote diagnostic subscription unavailable")
        if command not in READS | WRITES:
            raise ValueError("unsupported Engineering command")
        if "time_ns" in request:
            raise ValueError("remote commands use the owner clock")
        if command == "record-start":
            name = request["name"]
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
                raise ValueError("invalid recording name")
            # Only the existing Python backend is admitted by this adapter.
            path = self.root / "recordings" / name
            if path.exists() or path.is_symlink():
                raise ValueError("recording name already exists")
            request = {"path": str(path)}
        return host.call(command, request, now=monotonic_ns() - self.origin, engineering=session)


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
        host = owners.enter_context(open_host(args.build, args.root / "calibration.journal", model.nodes[1].boot_id,
                   "operator", authorize=lambda role, action, _: role == "operator" or
                   (role == "reader" and action in {"read", "open", "subscribe", "status"})))
        deployment = owners.enter_context(open_deployment(args)) if args.deployment_profile else None
        service = HostService(host, args.root, credentials, deployment)
        capabilities = {"measurement", "calibration", "recording", "diagnostics"}
        if deployment is not None:
            capabilities.add("prelinked-deployment")
        server = await asyncio.start_server(service.client, "127.0.0.1", args.port, limit=LIMIT)
        endpoint = server.sockets[0].getsockname()
        service.device = virtual_device(model, 1, firmware="VCLP-SIL/1", generation=3,
                                        catalog_hash=host.bank.catalog.sha256,
                                        capabilities=capabilities,
                                        endpoint=endpoint)
        discovery, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: DiscoveryEndpoint(lambda: identify(service.device)), local_addr=endpoint)
        print(json.dumps(identify(service.device)), flush=True)
        ticker = asyncio.create_task(service.tick())
        async with server:
            try:
                await stop.wait()
            finally:
                discovery.close()
                ticker.cancel()
                await asyncio.gather(ticker, return_exceptions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--build", type=Path, default=Path("build/host"))
    parser.add_argument("--deployment-profile", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    credentials = json.loads(args.credentials.read_bytes())
    if (not isinstance(credentials, dict) or set(credentials) != {"operator", "reader"}
            or any(not isinstance(key, str) or len(key) < 24 for key in credentials.values())
            or len(set(credentials.values())) != 2):
        parser.error("two distinct local credentials of at least 24 characters are required")
    asyncio.run(run(args, credentials))


if __name__ == "__main__":
    main()
