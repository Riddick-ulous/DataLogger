from struct import pack
import unittest

from firmware.loader.elf_envelope import inspect_arm_relocatable


def object_image(*, machine=40, kind=1, programs=0, offset=132, size=4, align=4, section_kind=1):
    return (
        pack("<16sHHIIIIIHHHHHH", b"\x7fELF\x01\x01\x01", kind, machine, 1,
             0, 0, 52, 0, 52, 0, programs, 40, 2, 0)
        + bytes(40)
        + pack("<10I", 0, section_kind, 2, 0, offset, size, 0, 0, align, 0)
        + bytes(4)
    )


class ElfEnvelope(unittest.TestCase):
    def inspect(self, data, **limits):
        return inspect_arm_relocatable(data, **({"artifact_limit": 1024, "mapped_limit": 16} | limits))

    def test_structural_objects(self):
        self.assertEqual(self.inspect(object_image())["mapped_bytes"], 4)
        self.assertEqual(self.inspect(object_image(section_kind=8, size=16))["mapped_bytes"], 16)

    def test_incompatible_and_malformed(self):
        for image in (object_image(machine=62), object_image(kind=2), object_image(programs=1),
                      object_image(offset=0xffffffff), object_image(align=3), object_image()[:100]):
            with self.subTest(image=image), self.assertRaises(ValueError):
                self.inspect(image)
        with self.assertRaisesRegex(ValueError, "screening budget"):
            self.inspect(object_image(section_kind=8, size=17))
        with self.assertRaisesRegex(ValueError, "artifact outside"):
            self.inspect(object_image(), artifact_limit=100)
