"""Compile one admitted Profile B group from validated Catalog descriptors."""
from dataclasses import dataclass

SCALARS = {f"{kind}{bits}": (kind, bits // 8) for kind in ("i", "u")
           for bits in (8, 16, 32, 64)}
SCALARS.update({"f32": ("f", 4), "f64": ("f", 8),
                "bool": ("u", 1), "enum32": ("i", 4)})
PROVENANCE = (("Context", 4), ("SourceSeq", 4), ("SourceNs", 8),
              ("DispatchNs", 8), ("Commit", 8), ("Release", 8),
              ("RevisionRef", 4), ("LostBefore", 4), ("Quality", 1), ("Local", 1))


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    width: int
    offset: int


@dataclass(frozen=True)
class Plan:
    catalog_sha256: str
    handles: tuple
    fields: tuple[Field, ...]
    record_bytes: int

    def writer_layout(self):
        return "".join(f"{field.kind}\t{field.width}\t{field.name}\n" for field in self.fields)


def compile_group(catalog, handles, block_bytes=524288, *, profile="B"):
    """Compile periodic selection in explicit subscription order."""
    handles = tuple(handles)
    if not handles or len(set(handles)) != len(handles) or not 1 <= block_bytes <= 524288:
        raise ValueError("invalid recording selection or block size")
    fields = [Field("time", "f", 8, 0), Field("CaptureNs", "u", 8, 8)]
    if profile == "A":
        fields.extend(Field(name, "u", width, offset) for name, width, offset in (
            ("DispatchNs", 8, 16), ("SourceNs", 8, 24), ("Commit", 8, 32),
            ("Release", 8, 40), ("SourceSeq", 4, 48), ("LostBefore", 4, 52),
            ("RevisionRef", 4, 56)))
    elif profile != "B":
        raise ValueError("invalid native recording profile")
    names = {field.name for field in fields}
    offset = 60 if profile == "A" else 16
    provenance = PROVENANCE if profile == "B" else (("Quality", 1), ("Local", 1))
    for handle in handles:
        obj = catalog.resolve(handle)
        scalar = SCALARS.get(obj["type"]["kind"])
        if scalar is None or "loggable" not in obj["capabilities"]:
            raise ValueError(f"{obj['name']} is outside scalar recording admission")
        name = obj["name"]
        columns = [(name, *scalar), *((f"{name}.{key}", "u", width) for key, width in provenance)]
        for field_name, kind, width in columns:
            if field_name in names or any(ch in field_name for ch in "\t\r\n\0"):
                raise ValueError("ambiguous or unsupported MDF channel name")
            fields.append(Field(field_name, kind, width, offset))
            names.add(field_name)
            offset += width
            if offset > block_bytes:
                raise ValueError("record exceeds the admitted block size")
    if profile == "A" and len({catalog.resolve(handle)["owner"] for handle in handles}) != 1:
        raise ValueError("Profile A requires one Catalog owner")
    return Plan(catalog.sha256, handles, tuple(fields), offset)
