"""Offline-only structural screening of the ICD-02 ARM ELF/PIC candidate."""

from struct import Struct

_HEADER = Struct("<16sHHIIIIIHHHHHH")
_SECTION = Struct("<10I")


def inspect_arm_relocatable(image, *, artifact_limit, mapped_limit):
    """Report allocated bytes and section kinds within caller-admitted bounds.

    Passing the envelope check leaves ABI, symbols, relocations and
    lifecycle admission to the loader policy.
    """
    if not isinstance(image, bytes) or not _HEADER.size <= len(image) <= artifact_limit:
        raise ValueError("ELF artifact outside admission bound")
    (ident, kind, machine, version, entry, program_offset, section_offset, flags,
     header_size, _, programs, section_size, count, names) = _HEADER.unpack_from(image)
    if (ident[:7] != b"\x7fELF\x01\x01\x01" or (kind, machine, version) != (1, 40, 1)
            or header_size != _HEADER.size):
        raise ValueError("expected little-endian ARM ELF32 relocatable object")
    if entry or program_offset or programs:
        raise ValueError("relocatable candidate cannot contain a program image")
    if (section_size != _SECTION.size or section_offset < header_size or not 1 <= count < 0xff00
            or names >= count or section_offset + count * section_size > len(image)):
        raise ValueError("invalid or extended ELF section table")

    mapped = 0
    kinds = set()
    for index in range(count):
        row = _SECTION.unpack_from(image, section_offset + index * section_size)
        _, section_kind, attributes, _, offset, size, link, _, align, _ = row
        if index == 0:
            if any(row):
                raise ValueError("invalid ELF null section")
            continue
        if link >= count or (align and align & (align - 1)):
            raise ValueError("invalid ELF section link or alignment")
        if section_kind != 8 and (offset > len(image) or size > len(image) - offset):
            raise ValueError("ELF section extends outside artifact")
        kinds.add(section_kind)
        if attributes & 2:
            alignment = max(align, 1)
            mapped = ((mapped + alignment - 1) & -alignment) + size
            if mapped > mapped_limit:
                raise ValueError("ELF section memory exceeds screening budget")
    return {"elf_flags": flags, "mapped_bytes": mapped, "sections": count,
            "section_kinds": tuple(sorted(kinds))}
