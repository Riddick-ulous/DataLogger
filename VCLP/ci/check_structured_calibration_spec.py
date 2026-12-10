"""Reproducible checks of the proposed calibration specification, not SDK tests."""
import argparse
from bisect import bisect_right
from fractions import Fraction
import json
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
VERIFICATION = ROOT / "architecture" / "verification"

C_LAYOUT = r'''
#include "contracts/abi/vclp_abi.h"
#ifdef __cplusplus
#define CHECK static_assert
#define ALIGN alignof
#else
#define CHECK _Static_assert
#define ALIGN _Alignof
#endif
typedef struct {
    vclp_api_v1_t prefix;
    vclp_status_t (*param_lookup)(vclp_ctx_t *, vclp_handle_t,
                                 double, double, uint32_t, double *);
    vclp_status_t (*param_part)(vclp_ctx_t *, vclp_handle_t,
                               uint32_t, uint32_t, uint32_t, void *, uint32_t);
    vclp_status_t (*param_trace)(vclp_ctx_t *, vclp_handle_t, const void *, uint32_t);
} candidate;
typedef struct {
    uint16_t version;
    uint8_t kind, flags;
    uint32_t nx, ny, x, y, values, size, reserved;
} image_header;
typedef struct {
    uint8_t revision[32];
    double x, y, wx, wy, result;
    uint32_t lx, hx, ly, hy, flags, instance;
} diagnostic;
CHECK(sizeof(void *) == 8, "LP64 host probe");
CHECK(sizeof(vclp_api_v1_t) == 56 && ALIGN(vclp_api_v1_t) == 8, "ABI 1.1 prefix");
CHECK(offsetof(vclp_api_v1_t, param_read) == 24, "scalar access");
CHECK(sizeof(candidate) == 80 && ALIGN(candidate) == 8, "LP64 candidate");
CHECK(offsetof(candidate, param_lookup) == 56, "lookup");
CHECK(offsetof(candidate, param_part) == 64, "part");
CHECK(offsetof(candidate, param_trace) == 72, "trace");
CHECK(sizeof(image_header) == 32 && offsetof(image_header, x) == 12, "image header");
CHECK(offsetof(image_header, reserved) == 28, "image padding");
CHECK(sizeof(diagnostic) == 96 && ALIGN(diagnostic) == 8, "diagnostic");
CHECK(offsetof(diagnostic, x) == 32 && offsetof(diagnostic, result) == 64, "FP data");
CHECK(offsetof(diagnostic, lx) == 72 && offsetof(diagnostic, instance) == 92, "indices");
'''

RUST_LAYOUT = r'''
#![allow(dead_code)]
#[path = "EXISTING_RUST_ABI"]
mod abi;
use abi::{Api, Context, Handle, Status};
use std::ffi::c_void;
use std::mem::{align_of, offset_of, size_of};
#[repr(C)]
struct Candidate {
    prefix: Api,
    lookup: Option<unsafe extern "C" fn(*mut Context, Handle, f64, f64, u32, *mut f64) -> Status>,
    part: Option<unsafe extern "C" fn(*mut Context, Handle, u32, u32, u32, *mut c_void, u32) -> Status>,
    trace: Option<unsafe extern "C" fn(*mut Context, Handle, *const c_void, u32) -> Status>,
}
fn main() {
    assert_eq!((size_of::<Api>(), align_of::<Api>(), offset_of!(Api, param_read)), (56, 8, 24));
    assert_eq!((size_of::<Candidate>(), align_of::<Candidate>()), (80, 8));
    assert_eq!((offset_of!(Candidate, lookup), offset_of!(Candidate, part),
                offset_of!(Candidate, trace)), (56, 64, 72));
}
'''


def axis_interval(knots, query, extrapolate):
    if len(knots) == 1:
        return [0, 0], Fraction(0), int(query != knots[0])
    low = min(max(bisect_right(knots, query) - 1, 0), len(knots) - 2)
    weight = (Fraction(query) - knots[low]) / (knots[low + 1] - knots[low])
    flag = 0
    if weight < 0 or weight > 1:
        if extrapolate:
            flag = 4
        else:
            flag = 1
            weight = max(0, min(1, weight))
    return [low, low + 1], Fraction(weight), flag


def interpolate(a, b, weight):
    if weight == 0:
        return a
    if weight == 1:
        return b
    # Rational oracle for each operation rounded to binary64.
    difference = float(Fraction(b) - Fraction(a))
    product = float(Fraction(difference) * Fraction(float(weight)))
    return float(Fraction(a) + Fraction(product))


def verify_vectors():
    vectors = json.loads((VERIFICATION / "structured-calibration-vectors.json").read_text())
    for vector in vectors:
        axes = [vector["x"]] + ([vector["y"]] if "y" in vector else [])
        decisions = [axis_interval(axis, query, extrapolate)
                     for axis, query, extrapolate in zip(
                         axes, vector["query"], vector.get("extrapolate", [False] * len(axes)))]
        intervals, weights, flags = zip(*decisions)
        assert list(intervals) == vector["intervals"], vector["id"]
        assert list(weights) == list(map(Fraction, vector["weights"])), vector["id"]
        assert sum(flag << i for i, flag in enumerate(flags)) == vector["flags"], vector["id"]
        lo, hi = intervals[0]
        values = vector["values"]
        if len(axes) == 1:
            result = interpolate(values[lo], values[hi], weights[0])
        else:
            ny = len(axes[1])
            ylo, yhi = intervals[1]
            first = interpolate(values[lo * ny + ylo], values[hi * ny + ylo], weights[0])
            second = interpolate(values[lo * ny + yhi], values[hi * ny + yhi], weights[0])
            result = interpolate(first, second, weights[1])
        assert result == vector["expected"], vector["id"]
    print(f"PASS: {len(vectors)} numeric specification vectors.")


def verify_traceability():
    architecture = VERIFICATION.parent
    ids = set()
    for path in (architecture / "work_packages").glob("*.json"):
        manifest = json.loads(path.read_text())
        tests = [test for test in manifest["acceptance_tests"] if test["id"].startswith("SC-")]
        if not tests:
            continue
        mirror = architecture / "test_specs" / path.name
        assert json.loads(mirror.read_text()) == manifest["acceptance_tests"], path.name
        assert all(test["status"] == "not_run" for test in tests), path.name
        ids.update(test["id"] for test in tests)
    irr = (architecture / "text" / "VCLP_IRR_Rev1.1.md").read_text()
    references = re.findall(r"\bSC-[ABCDE][0-9]{2}\b", irr)
    assert set(references) == ids and len(references) == len(ids), sorted(ids)
    assert {ident[3] for ident in ids} == set("ABCDE")
    print(f"PASS: {len(ids)} calibration acceptance criteria trace to WP test specs.")


def verify_layout(cc, cxx, rustc):
    with TemporaryDirectory() as directory:
        path = Path(directory)
        probe = path / "probe.c"
        probe.write_text(C_LAYOUT)
        for compiler, language, standard in ((cc, "c", "c11"), (cxx, "c++", "c++17")):
            subprocess.run([compiler, "-x", language, f"-std={standard}", "-Wall", "-Wextra",
                            "-Werror", "-fsyntax-only", "-I", ROOT, probe], check=True)
        rs = path / "probe.rs"
        rs.write_text(RUST_LAYOUT.replace("EXISTING_RUST_ABI", str(ROOT / "sdk/rust/abi.rs")))
        binary = path / "probe"
        subprocess.run([rustc, "--edition=2021", rs, "-o", binary], check=True)
        subprocess.run([binary], check=True)
    print("PASS: C, C++ and Rust LP64 candidate layout; no ARM or runtime qualification.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--cxx", default="c++")
    parser.add_argument("--rustc", default="rustc")
    args = parser.parse_args()
    verify_vectors()
    verify_traceability()
    verify_layout(args.cc, args.cxx, args.rustc)
