"""Offline composition tests; optional exact historical archive replay."""
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zipfile

import compose_011d02b as gate


class ComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tools=os.environ.get('VCLP_RK3506_TOOLS')
        baseline=os.environ.get('VCLP_011C_BASELINE_REVIEW')
        if not tools or not baseline:
            raise unittest.SkipTest('Pinned SDK helpers and historical review archive required')
        cls.base=gate.load_fit(Path(tools))
        path=Path(baseline)
        if gate.sha(path.read_bytes())!=gate.BASE_ZIP:
            raise ValueError('Historical archive digest differs')
        with zipfile.ZipFile(path) as z:
            cls.raw=z.read('candidate/amp.img')
            cls.old=gate.check_payloads(cls.base,cls.raw,gate.BASE_CORES)
            cls.shared={name:z.read(name) for name in gate.SHARED_SOURCES}
        # Fixture only: substitute synthetic test bytes, never accept as a real R03 artifact.
        cls.r03=[b'new-zero', b'new-one', b'new-two']
        cls.fixture_pins=tuple(map(gate.sha,cls.r03))

    def test_exact_baseline_identity(self):
        self.assertEqual(gate.sha(self.raw),gate.BASE_IMAGE)
        self.assertEqual(gate.sha(self.base.canonical(self.old)),gate.BASE_FIT)
        self.assertEqual(len(self.shared),len(gate.SHARED_SOURCES))

    def test_replace_only_core1(self):
        with patch.object(gate,'R03_CORES',self.fixture_pins):
            fit, selected=gate.compose(self.base,self.old,self.r03)
        self.assertEqual(selected,[self.old[0],self.r03[1],self.old[2]])
        self.assertEqual(self.base.source_payloads(fit),selected)
        self.assertEqual(self.base.canonical(selected),fit)

    def test_reject_wrong_r03_or_baseline(self):
        with self.assertRaises(ValueError):
            gate.compose(self.base,self.old,self.r03)
        with patch.object(gate,'R03_CORES',self.fixture_pins):
            with self.assertRaises(ValueError):
                gate.compose(self.base,[b'modified',*self.old[1:]],self.r03)
            with self.assertRaises(ValueError):
                gate.compose(self.base,self.old,[b'wrong',*self.r03[1:]])

    def test_reject_modified_fit(self):
        with patch.object(gate,'R03_CORES',self.fixture_pins):
            fit,_=gate.compose(self.base,self.old,self.r03)
        corrupted=fit.replace(self.r03[1],b'new-ONE',1)
        self.assertNotEqual(corrupted,fit)
        with self.assertRaises((ValueError,RuntimeError)):
            gate.check_payloads(self.base,corrupted,(gate.BASE_CORES[0],self.fixture_pins[1],gate.BASE_CORES[2]))


class ElfTests(unittest.TestCase):
    @staticmethod
    def elf(addr=0x03a00000,memsz=0x100000,flags=0x05000400):
        ident=b'\x7fELF\x01\x01\x01'+bytes(9)
        header=struct.pack('<HHIIIIIHHHHHH',2,40,1,0x03a00000,52,0,flags,52,32,1,0,0,0)
        segment=struct.pack('<8I',1,84,addr,addr,4,memsz,5,4)
        return ident+header+segment+b'code'

    def test_valid_private_segment(self):
        self.assertEqual(gate.elf_extent(self.elf())[0]['memory_bytes'],0x100000)

    def test_reject_overflow_wrong_core_soft_float(self):
        for raw in (self.elf(memsz=0x100001),self.elf(addr=0x03e00000),self.elf(flags=0x05000200),self.elf()[:-1]):
            with self.subTest(raw=raw),self.assertRaises(ValueError): gate.elf_extent(raw)


if __name__=='__main__': unittest.main()
