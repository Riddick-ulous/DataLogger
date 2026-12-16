"""JSON-lines deployment CLI for an independently supervised host owner."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys

from engineering.common.native_deployment import EngineeringDeployment, NativeOwnerPipe


class StaleGeneration(ValueError):
    pass


def dispatch(service, request):
    command = request["command"]
    session = service.session
    if command == "status":
        return session.deployment()
    if command == "system-status":
        return service.system_status()
    if command == "readback":
        return service.readback()
    if command in {"active-bundle", "artifact-read"}:
        current = session.deployment().get("active_generation", 0)
        expected = request["expected_generation"]
        if type(expected) is not int or expected != current:
            raise StaleGeneration("deployment generation changed, refresh status")
        if command == "active-bundle":
            return service.active_bundle(expected)
        return service.read_active_component(expected, request["digest"], request["offset"])
    raw = request["manifest"].encode()
    if command == "resource-admission":
        return service.describe_resources(raw)
    if command == "stage":
        if "sizes" in request:
            return service.transfer_status(raw, sizes=request["sizes"])
        return service.transfer_status(raw)
    if command == "upload":
        return {"received": service.upload(raw, request["digest"], request["offset"],
                                           bytes.fromhex(request["hex"]))}
    if command == "validate":
        result = {"identity": session.validate_deployment(raw)}
        if scope := getattr(service, "validation_scope", None):
            result.update(validation_scope=scope, activation_available=False,
                          validation=service.validation_evidence(raw))
        return result
    operations = {"activate": session.activate_deployment, "verify": session.reconcile_deployment,
                  "rollback": session.rollback_deployment, "recover": session.recover_deployment}
    operation = operations[command]
    current = session.deployment().get("active_generation", 0)
    expected = request["expected_generation"]
    if type(expected) is not int or expected != current:
        raise StaleGeneration("deployment generation changed, refresh status")
    return {"identity": operation(raw), "status": session.deployment()}


def serve(service, stream, output):
    for line in iter(lambda: stream.readline(3 * 1024 * 1024 + 1), ""):
        if len(line) > 3 * 1024 * 1024:
            print(json.dumps({"error": {"code": "INVALID_REQUEST", "message": "request too large"}}),
                  file=output, flush=True)
            return
        try:
            result = {"result": dispatch(service, json.loads(line))}
        except (ValueError, PermissionError, RuntimeError, OSError, AttributeError, KeyError, TypeError) as error:
            if isinstance(error, StaleGeneration):
                code = "STALE_GENERATION"
            elif isinstance(error, PermissionError):
                code = "ACCESS_DENIED"
            elif isinstance(error, RuntimeError):
                code = "DEPLOYMENT_STATE"
            elif isinstance(error, OSError):
                code = "IO_UNAVAILABLE"
            else:
                code = "INVALID_REQUEST"
            result = {"error": {"code": code, "message": str(error)}}
        print(json.dumps(result), file=output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--owner-command-fd", type=int, required=True)
    parser.add_argument("--owner-reply-fd", type=int, required=True)
    parser.add_argument("--editable", action="store_true")
    args = parser.parse_args()
    # Host-local operator policy is supplied by the supervisor, never by
    # a request. One management process owns the inherited pipe at a time.
    principal = "local-operator"
    authorize = lambda actor, action, _: actor == principal and (args.editable or action == "read")
    args.root.mkdir(parents=True, exist_ok=True)
    with (os.fdopen(args.owner_command_fd, "w") as commands,
          os.fdopen(args.owner_reply_fd) as replies,
          (args.root / "management.lock").open("a") as lock):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"error": {"code": "MANAGEMENT_BUSY", "message": "owner already attached"}}))
            return
        service = EngineeringDeployment(args.root, json.loads(args.profile.read_bytes()),
                                        NativeOwnerPipe(commands, replies), principal, authorize)
        serve(service, sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
