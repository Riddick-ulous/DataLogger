"""Local JSON-lines engineering CLI for the admitted Virtual ECU host runtime."""
import argparse
from hashlib import sha256
import json
import os
from struct import unpack
from pathlib import Path
import subprocess
import sys
from uuid import UUID

from core.datasets.revision import Dataset
from engineering.common.session import EngineeringSession
from services.calibration.journal import FileJournal
from services.calibration.local import LocalCalibration
from services.mdf.committed import Observation
from services.measurement.acquisition import AcquisitionManager
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.native_bank import NativeBank


class HostClient:
    def __init__(self, bank, dataset, boot, journal, principal, *, editable):
        self.bank, self.boot = bank, boot
        self.seq = 0
        self.authorize = lambda actor, action, _: actor == principal and (
            editable or action.lower() in {"read", "open", "subscribe", "status"})
        self.service = LocalCalibration(bank.catalog, dataset, bank, authorize=self.authorize,
                                        journal=journal)
        self.engineering = EngineeringSession(principal, calibration=self.service,
                                              authorize=self.authorize)
        self.source = ("signal", 1)
        self.diagnostic = ("D4", 1)
        self.operating_point = ("D3", 1)
        self.trace_losses = 0
        self.acquisition = AcquisitionManager((boot, 3), [self.source, self.diagnostic,
                                                          self.operating_point], self.authorize)
        self.subscription = self.acquisition.open(principal, expires_ns=(1 << 64) - 1, now_ns=0)
        self.acquisition.subscribe(self.subscription, self.source, interval_ns=0, depth=16)
        self.acquisition.subscribe(self.subscription, self.diagnostic, interval_ns=0, depth=16)
        self.acquisition.subscribe(self.subscription, self.operating_point, interval_ns=0, depth=16)

    def call(self, cmd, args):
        eng = self.engineering
        if cmd == "status":
            return eng.status()
        if cmd == "catalog":
            view = eng.catalog(parameters_only=args.get("parameters_only", False))
            term = args.get("filter", "").casefold()
            return [row for row in view["objects"] if term in row["name"].casefold()]
        if cmd == "history":
            return eng.history()
        if cmd == "frame":
            self.seq += 1
            self.bank.send(f"1 0 {self.seq} 0 {self.seq} {self.seq} 1 {self.boot} 0204000000000000")
            if self.bank.reply() != "rx 0":
                raise RuntimeError("native frame rejected")
            self.bank.send("2")
            tag, _, raw = self.bank.reply().partition(" ")
            if tag != "data":
                raise RuntimeError("expected native observation")
            row = Observation.from_native_line(raw)
            if self.bank.reply() != "drained":
                raise RuntimeError("native drain failed")
            self.acquisition.publish((row.boot.hex(), row.generation), self.source, row.source_ns,
                                     row.bits, now_ns=self.seq)
            self.bank.send("11")
            while True:
                fields = self.bank.reply().split()
                if len(fields) == 2 and fields[0] == "traces":
                    self.trace_losses += int(fields[1])
                    break
                if len(fields) != 5 or fields[0] != "trace":
                    raise RuntimeError("native trace drain failed")
                _, binding, ordinal, status, raw = fields
                revision, x, y, tx, ty, result, xlo, xhi, ylo, yhi, flags, instance = unpack(
                    "<32s5d6I", bytes.fromhex(raw))
                trace = {"revision": revision.hex(), "x": x, "y": y, "weights": [tx, ty],
                         "result": result, "cells": [xlo, xhi, ylo, yhi], "flags": flags,
                         "instance": instance, "binding": int(binding), "ordinal": int(ordinal),
                         "release": row.release, "status": int(status)}
                self.acquisition.publish((row.boot.hex(), row.generation), self.diagnostic,
                                         row.dispatch_ns, trace, now_ns=self.seq)
                point = {key: trace[key] for key in ("revision", "x", "y", "result", "instance",
                                                     "binding", "ordinal", "release", "status")}
                self.acquisition.publish((row.boot.hex(), row.generation), self.operating_point,
                                         row.dispatch_ns, point, now_ns=self.seq)
            return self.seq
        if cmd == "measure":
            values, drops = self.acquisition.drain(self.subscription, self.source, now_ns=self.seq)
            return {"samples": [(t, unpack("<d", bits.to_bytes(8, "little"))[0])
                                for t, bits in values], "dropped": drops}
        if cmd in {"active-cell", "operating-point"}:
            source = self.diagnostic if cmd == "active-cell" else self.operating_point
            values, drops = self.acquisition.drain(self.subscription, source, now_ns=self.seq)
            return {"samples": values, "dropped": drops, "native_trace_drops": self.trace_losses}
        if cmd == "parameter":
            catalog = eng.catalog(parameters_only=True)
            if not any(row["object_id"] == args["object"] for row in catalog["objects"]):
                raise ValueError("unknown calibration object")
            return self.service.active.read(args["object"])
        tx = UUID(args["tx"])
        now = args.get("time_ns", self.seq)
        if cmd == "cell":
            return str(eng.stage_cell(tx, args["base"], args["object"], args["coordinates"],
                                      args["value"], now, operation=args.get("operation", "set")))
        if cmd == "compare":
            return eng.compare(eng._own(tx, "read").target)
        if cmd == "outcome":
            return eng.outcome(tx)
        if cmd in {"validate", "prepare", "activate", "abort"}:
            method = "activate_at_boundary" if cmd == "activate" else cmd
            getattr(eng, method)(tx, now)
            return eng.outcome(tx)
        raise ValueError("unknown engineering command")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=Path("build/host"))
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--editable", action="store_true", help="enable calibration for this local host operator")
    args = parser.parse_args()
    model = VirtualECU(42)
    model.boot()
    boot = model.nodes[1].boot_id
    with subprocess.Popen([args.build / "vclp_virtual_runtime", "--calibration-trace"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, bufsize=1) as process:
        bank = NativeBank(process, args.build)
        raw = (args.build / "generated_virtual_bindings.dataset.json").read_bytes()
        initial = Dataset.load(bank.catalog, raw, sha256(raw).hexdigest())
        bank.send(boot)
        host = HostClient(bank, initial, boot, FileJournal(args.journal),
                          str(os.getuid()), editable=args.editable)
        try:
            for line in sys.stdin:
                try:
                    request = json.loads(line)
                    result = {"result": host.call(request["command"], request)}
                except (KeyError, TypeError, ValueError, PermissionError, RuntimeError) as error:
                    result = {"error": str(error)}
                print(json.dumps(result), flush=True)
        finally:
            bank.send("3")
            bank.reply()
            process.stdin.close()
        if process.wait(timeout=5):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
