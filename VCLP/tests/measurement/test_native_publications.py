"""Golden and bounded-decoder checks for the native authored Host bridge."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from services.measurement.native_publications import (
    BLOCK_BYTES, HEADER_BYTES, MAX_OBSERVATIONS, OBSERVATION_BYTES,
    NativePublicationReceiver, OwnerBinding, decode_block,
)


def block_for(rows, *, boot=bytes(range(16)), version=1, revision=b'', generation=6):
    data = bytearray(BLOCK_BYTES)
    struct.pack_into('<4sHHIHH16sBBHIIQQQB3x32sII', data, 0,
                     b'VCPB', version, HEADER_BYTES, BLOCK_BYTES, len(rows), int(bool(revision)),
                     boot, 2, 3, 4, 5, generation, 7, 8, 9, int(bool(revision)),
                     revision.ljust(32, b'\0'), 0, 0)
    for index, (slot, kind) in enumerate(rows):
        struct.pack_into('<HBBQQIII', data, HEADER_BYTES + index * OBSERVATION_BYTES,
                         slot, kind, 0 if index % 2 == 0 else 1, 0x1122334455667788 + index,
                         11 + index, 12 + index, 13 + index, generation)
    return bytes(data)


class NativePublicationsTest(unittest.TestCase):
    def test_cpp_python_golden_vector_and_slot_65535(self):
        compiler = shutil.which('g++')
        self.assertIsNotNone(compiler)
        root = Path(__file__).resolve().parents[2]
        source = root / 'tests/measurement/native_publication_vector.cpp'
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'vector'
            subprocess.run([compiler, '-std=c++20', '-pthread', '-I', str(root),
                            '-I', str(root / 'contracts/abi'), str(source), '-o', str(binary)],
                           check=True, capture_output=True, text=True, timeout=60)
            encoded = subprocess.run([str(binary), str(Path(folder) / 'pub.fifo')],
                                     check=True, capture_output=True, text=True, timeout=5).stdout.strip()
        expected = bytearray(BLOCK_BYTES)
        struct.pack_into('<4sHHIHH16sBBHIIQQQB3x32sII', expected, 0,
                         b'VCPB', 1, HEADER_BYTES, BLOCK_BYTES, 1, 1, bytes(range(16)),
                         2, 3, 4, 5, 6, 7, 8, 9, 1, bytes(range(32)), 0, 0)
        struct.pack_into('<HBBQQIII', expected, HEADER_BYTES,
                         65535, 7, 0, 0x1122334455667788, 11, 12, 13, 6)
        self.assertEqual(encoded, expected.hex())
        decoded = decode_block(bytes.fromhex(encoded), boot=bytes(range(16)),
                               bindings={65535: OwnerBinding(7, 2, 3, 5, 4, 6)})
        row = decoded.observations[0]
        self.assertEqual((row.slot, row.bits, row.source_ns, row.source_seq, row.epoch, row.quality),
                         (65535, 0x1122334455667788, 11, 12, 13, 0))
        self.assertEqual((row.release, row.commit, row.dispatch_ns, row.parameter_revision),
                         (7, 8, 9, bytes(range(32))))
        self.assertIsNone(decoded.producer_lost_before)
        self.assertEqual(decoded.transport_lost_before, 0)

    def test_closed_reader_failure_is_reported_without_sigpipe_termination(self):
        compiler = shutil.which('g++')
        self.assertIsNotNone(compiler)
        root = Path(__file__).resolve().parents[2]
        source = root / 'tests/measurement/native_publication_vector.cpp'
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'vector'
            subprocess.run([compiler, '-std=c++20', '-pthread', '-I', str(root),
                            '-I', str(root / 'contracts/abi'), str(source), '-o', str(binary)],
                           check=True, capture_output=True, text=True, timeout=60)
            result = subprocess.run([str(binary), str(Path(folder) / 'closed.fifo'), 'closed-reader'],
                                    check=True, capture_output=True, text=True, timeout=5)
        self.assertIn('contained', result.stdout)

    def test_stalled_reader_detaches_without_waiting_on_control_path(self):
        compiler = shutil.which('g++')
        self.assertIsNotNone(compiler)
        root = Path(__file__).resolve().parents[2]
        source = root / 'tests/measurement/native_publication_vector.cpp'
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'vector'
            subprocess.run([compiler, '-std=c++20', '-pthread', '-I', str(root),
                            '-I', str(root / 'contracts/abi'), str(source), '-o', str(binary)],
                           check=True, capture_output=True, text=True, timeout=60)
            result = subprocess.run([str(binary), str(Path(folder) / 'stalled.fifo'), 'stalled-reader'],
                                    check=True, capture_output=True, text=True, timeout=8)
        self.assertIn('stalled-reader detached', result.stdout)

    def test_supported_types_and_partial_nonblocking_reads(self):
        bindings = {slot: OwnerBinding(slot + 1, 2, 3, 5, 4, 6) for slot in range(12)}
        encoded = block_for([(slot, slot + 1) for slot in range(12)], revision=bytes(range(32)))
        decoded = decode_block(encoded, boot=bytes(range(16)), bindings=bindings)
        self.assertEqual([row.type for row in decoded.observations], list(range(1, 13)))
        self.assertEqual([row.quality for row in decoded.observations[:2]], [0, 1])
        read_fd, write_fd = os.pipe()
        try:
            os.set_blocking(read_fd, False)
            receiver = NativePublicationReceiver('/unused', boot=bytes(range(16)), bindings=bindings,
                                                 max_blocks_per_cycle=2)
            receiver.fd = read_fd
            read_fd = -1
            os.write(write_fd, encoded[:711])
            self.assertEqual(receiver.drain(), ())
            os.write(write_fd, encoded[711:])
            self.assertEqual(len(receiver.drain()), 1)
            receiver.close()
        finally:
            os.close(write_fd)
            if read_fd >= 0:
                os.close(read_fd)

    def test_selection_changes_filter_queued_blocks_without_misclassifying_sources(self):
        source = {slot: OwnerBinding(5, 2, 3, 5, 4, 6) for slot in (1, 2, 3)}
        receiver = NativePublicationReceiver('/unused', boot=bytes(range(16)),
                                             bindings={1: source[1], 2: source[2]},
                                             source_bindings=source)
        read_fd, write_fd = os.pipe()
        try:
            os.set_blocking(read_fd, False)
            receiver.fd = read_fd
            read_fd = -1
            queued = block_for([(1, 5), (2, 5)])
            os.write(write_fd, queued)
            receiver.replace_bindings({1: source[1]})
            result = receiver.drain()
            self.assertEqual([[row.slot for row in commit.observations] for commit in result], [[1]])
            self.assertEqual(receiver.malformed, 0)

            os.write(write_fd, queued)
            receiver.replace_bindings({1: source[1], 3: source[3]})
            result = receiver.drain()
            self.assertEqual([[row.slot for row in commit.observations] for commit in result], [[1]])
            self.assertEqual(receiver.malformed, 0)
        finally:
            receiver.close()
            os.close(write_fd)
            if read_fd >= 0:
                os.close(read_fd)

    def test_rejects_bad_version_count_length_slot_type_and_owner(self):
        good = block_for([(4, 5)])
        binding = {4: OwnerBinding(5, 2, 3, 5, 4, 6)}
        def reject(data, bindings=binding, boot=bytes(range(16))):
            with self.assertRaises(ValueError):
                decode_block(data, boot=boot, bindings=bindings)
        bad_version = bytearray(good); struct.pack_into('<H', bad_version, 4, 2); reject(bad_version)
        bad_count = bytearray(good); struct.pack_into('<H', bad_count, 12, MAX_OBSERVATIONS + 1); reject(bad_count)
        reject(good[:-1])
        reject(good, bindings={})
        bad_type = bytearray(good); bad_type[HEADER_BYTES + 2] = 8; reject(bad_type)
        bad_generation = bytearray(good); struct.pack_into('<I', bad_generation, 40, 7); reject(bad_generation)
        reject(good, boot=b'\xff' * 16)


if __name__ == '__main__':
    unittest.main()
