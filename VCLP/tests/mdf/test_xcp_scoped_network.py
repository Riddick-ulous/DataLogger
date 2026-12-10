"""Independent XCP-on-UDP client exercising the actual scoped XCPlite binary."""
import csv
import os
from pathlib import Path
import socket
import subprocess
from struct import pack, unpack_from
import tempfile
from time import monotonic, sleep
import unittest

import mdfreader

from core.catalog.catalog import Catalog
from services.mdf.committed import Observation, write_committed
from services.standards.committed_measurement import CommittedMeasurement
from services.standards.xcp_mapping import XcpAddressMap
from services.standards.xcplite_readonly import LoopbackReadOnly, generated_a2l
from simulation.virtual_ecu.runtime_replay import run_capture

LIB = os.environ.get("VCLP_SCOPED_XCPLITE")
BUILD = Path(__file__).resolve().parents[2] / "build/host"


@unittest.skipUnless(LIB, "set VCLP_SCOPED_XCPLITE to the scoped shared library")
class ScopedXcpNetwork(unittest.TestCase):
    def test_isolated_scalar_and_artifact_interop(self):
        catalog = Catalog.load((BUILD / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        mapping = XcpAddressMap(catalog, 3)
        replay = run_capture(BUILD / "vclp_virtual_runtime")[0]
        observations = []
        for line in replay.rows:
            observations.append(Observation.from_native_line(line))
        measurement = CommittedMeasurement(mapping, 3, catalog.sha256, extension=0x80,
                                           boot=bytes.fromhex(replay.boot))
        measurement.publish(observations[:1])
        endpoint = LoopbackReadOnly(LIB, mapping, measurement)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        endpoint.start(port)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(4)
                client.connect(("127.0.0.1", port))
                seq = 0

                def command(data):
                    nonlocal seq
                    seq += 1
                    client.send(pack("<HH", len(data), seq) + data)
                    packet = client.recv(4096)
                    self.assertEqual(len(packet) - 4, unpack_from("<H", packet)[0])
                    return packet[4:]

                self.assertEqual(command(b"\xff\x00")[:2], b"\xff\x04")
                self.assertIn(b"VCLP", command(b"\xfa\x00"))
                header = command(b"\xfa\x04")
                self.assertEqual(header[:2], b"\xff\x00")
                remaining, = unpack_from("<I", header, 4)
                artifact = bytearray()
                while remaining:
                    amount = min(remaining, 32)
                    data = command(bytes((0xf5, amount)))
                    self.assertEqual(len(data), amount + 1)
                    self.assertEqual(data[0], 0xff)
                    artifact.extend(data[1:])
                    remaining -= amount
                self.assertEqual(artifact, generated_a2l(mapping))
                self.assertIn(b"ECU_ADDRESS 0x2", artifact)
                read = lambda size, ext, address: command(pack("<BBBBI", 0xf4, size, 0, ext, address))
                first = read(8, 0x80, 2)
                self.assertEqual(first[0], 0xff)
                measurement.publish(observations[1:])
                second = read(8, 0x80, 2)
                self.assertEqual(second[0], 0xff)
                for size, ext, addr in ((7, 0x80, 2), (8, 0, 2), (8, 0x80, 1),
                                        (8, 0x80, 0xffffffff), (8, 0xfd, 2)):
                    self.assertEqual(read(size, ext, addr), b"\xfe\x24")
                for forbidden in (b"\xf0\x01\x10", pack("<BBBBI", 0xf3, 1, 0, 0x80, 2) + b"x",
                                  b"\xe9", b"\xfa\x05"):
                    self.assertEqual(command(forbidden), b"\xfe\x24")
                def expect_ok(data):
                    self.assertEqual(command(data)[0], 0xff)

                expect_ok(b"\xd6")  # FREE_DAQ
                expect_ok(pack("<BBH", 0xd5, 0, 2))
                for daq, odts in ((0, 2), (1, 1)):
                    expect_ok(pack("<BBHB", 0xd4, 0, daq, odts))
                for daq, odt in ((0, 0), (0, 1), (1, 0)):
                    expect_ok(pack("<BBHBB", 0xd3, 0, daq, odt, 1))
                for daq, odt in ((0, 0), (0, 1), (1, 0)):
                    expect_ok(pack("<BBHBB", 0xe2, 0, daq, odt, 0))
                    self.assertEqual(command(pack("<BBBBI", 0xe1, 0xff, 8, 0, 2)), b"\xfe\x24")
                    expect_ok(pack("<BBBBI", 0xe1, 0xff, 8, 0x80, 2))
                for daq in (0, 1):
                    expect_ok(pack("<BBHHBB", 0xe0, 0x10, daq, endpoint.event, 1, 0))
                    expect_ok(pack("<BBH", 0xde, 2, daq))
                expect_ok(b"\xdd\x01")
                endpoint.emit_commit()
                received = set()
                while len(received) < 3:
                    datagram = client.recv(4096)
                    while datagram:
                        length = int.from_bytes(datagram[:2], "little")
                        dto = datagram[4:4 + length]
                        self.assertEqual(len(dto), length)
                        datagram = datagram[4 + length:]
                        key = (int.from_bytes(dto[2:4], "little"), dto[0])
                        self.assertNotIn(key, received)
                        received.add(key)
                        self.assertEqual(dto[-8:], second[1:])
                self.assertEqual(received, {(0, 0), (0, 1), (1, 0)})
                expect_ok(b"\xdd\x00")
                expect_ok(b"\xfe")
            if reference := os.environ.get("VCLP_XCP_REFERENCE_CLIENT"):
                with tempfile.TemporaryDirectory() as directory:
                    destination = Path(directory)
                    result = destination / "client.log"
                    with result.open("w+", encoding="utf-8") as log:
                        proc = subprocess.Popen(
                            [reference, "--udp", "--dest-addr", f"127.0.0.1:{port}",
                             "--upload-a2l", "--a2l", str(destination / "received.a2l"),
                             "--list-mea", ".*", "--mea", "Signal.Value1", "--default-event", "0",
                             "--time", "1", "--csv", str(destination / "daq.csv")],
                            cwd=destination, stdout=log,
                            stderr=subprocess.STDOUT)
                        deadline = monotonic() + 10
                        try:
                            while proc.poll() is None and monotonic() < deadline:
                                endpoint.emit_commit()
                                sleep(0.01)
                            self.assertEqual(proc.wait(timeout=1), 0, result.read_text())
                        finally:
                            if proc.poll() is None:
                                proc.kill()
                                proc.wait()
                    self.assertEqual((destination / "received.a2l").read_bytes(),
                                     generated_a2l(mapping))
                    with (destination / "daq.csv").open(newline="", encoding="utf-8") as file:
                        decoded = list(csv.DictReader(file))
                    self.assertTrue(decoded)
                    self.assertTrue(all(float(row["value"]) == unpack_from("<d", second, 1)[0]
                                        for row in decoded))
            measurement.retire()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as retired:
                retired.settimeout(4)
                retired.connect(("127.0.0.1", port))
                retired.send(pack("<HHBB", 2, 1, 0xff, 0))
                self.assertEqual(retired.recv(4096)[4], 0xff)
                def retired_command(payload):
                    retired.send(pack("<HH", len(payload), 2) + payload)
                    return retired.recv(4096)[4:]
                self.assertEqual(retired_command(pack("<BBBBI", 0xf4, 8, 0, 0x80, 2)),
                                 b"\xfe\x24")
                for daq_setup in (b"\xd6", pack("<BBH", 0xd5, 0, 1),
                                  pack("<BBHB", 0xd4, 0, 0, 1),
                                  pack("<BBHBB", 0xd3, 0, 0, 0, 1),
                                  pack("<BBHBB", 0xe2, 0, 0, 0, 0)):
                    self.assertEqual(retired_command(daq_setup)[0], 0xff)
                self.assertEqual(retired_command(pack("<BBBBI", 0xe1, 0xff, 8, 0x80, 2)),
                                 b"\xfe\x24")
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "checked.mf4"
                write_committed(path, observations, {1: "Derived"})
                samples = mdfreader.Mdf(str(path)).get_channel_data("Derived")
                self.assertEqual(first[1:] + second[1:], samples.astype("<f8").tobytes())

        finally:
            endpoint.close()
