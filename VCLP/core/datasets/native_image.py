"""Encode one validated Catalog curve/map into the approved local Binary64 image."""
from math import isfinite
from struct import pack


def encode_native_image(catalog, dataset, identity, *, max_x, max_y=0,
                        fixed=False, extrapolate_x=False, extrapolate_y=False):
    if dataset.catalog_hash != catalog.sha256:
        raise ValueError("dataset Catalog mismatch")
    descriptor = catalog.resolve(catalog.handle(identity))
    kind = descriptor["kind"]
    if kind not in ("curve", "map"):
        raise ValueError("expected structured parameter")
    table = dataset.read(identity)
    x, y = table["x"], table.get("y", [])
    nx, ny = len(x), len(y)
    if not nx or nx > max_x or ny > max_y or (fixed and (nx, ny) != (max_x, max_y)):
        raise ValueError("parameter image dimensions are not admitted")
    if (kind == "map") != bool(ny) or (extrapolate_x and nx < 2) or (extrapolate_y and ny < 2):
        raise ValueError("invalid native shape or extrapolation configuration")
    values = [cell for row in table["values"] for cell in row] if ny else table["values"]
    for axis in (x, y):
        if any(b - a < 2.**-200 for a, b in zip(axis, axis[1:])):
            raise ValueError("axis spacing outside Binary64 profile")
    elements = [*x, *y, *values]
    if any(not isfinite(value) or abs(value) > 2.**200 for value in elements):
        raise ValueError("parameter value outside Binary64 profile")
    offset = 32 + 8 * (nx + ny)
    size = 32 + 8 * len(elements)
    if size > 0xffffffff:
        raise ValueError("native image size overflow")
    flags = int(extrapolate_x) | (int(extrapolate_y) << 1)
    return pack("<HBB7I", 1, 2 if ny else 1, flags, nx, ny, 32,
                32 + 8 * nx if ny else 0, offset, size, 0) + pack(f"<{len(elements)}d", *elements)
