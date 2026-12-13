# VCLP Function Library — FL01 / 0.1.0 contract

**Current library release: 0.7.0 (FL07).** See [FL02 Statistics and Signal Utilities](FL02.md), [FL03 Filters and Signal Processing](FL03.md), [FL04 Control and Anti-Windup](FL04.md), [FL05 State Estimation and Sensor Fusion](FL05.md), [FL06 Automotive Engineering Functions](FL06.md), [FL07 Signal Conditioning, Quality and Fallback](FL07.md), [FL02 resources](resources-fl02.json), [FL03 resources](resources-fl03.json), [FL04 resources](resources-fl04.json), [FL05 resources](resources-fl05.json), [FL06 resources](resources-fl06.json) and [FL07 resources](resources-fl07.json). The standalone runner builds and tests all seven increments. The following FL01 contract remains in force.

Optional C11 numerical primitives for native applications (AR25, AR51, ICD-02).
Standalone, no VCLP runtime, headers, scheduler, dataset store, GUI, or Application
ABI changes. Statically link `vclp::functions` into an application; C++ can include
`<vclp/functions/functions.h>` directly. Both binary32 (`_f32`, `float`) and
binary64 (`_f64`, `double`) are instantiated from the same private typed template.
This is the first increment of WP1.12, not full WP acceptance.

## Build and test

From this directory (Windows: Developer PowerShell for the MSVC toolset):

```sh
python -B tools/run_tests.py --out /path/outside/repository/fl07-release
```

On Windows use `--out C:\temp\fl07-release`. Output directory must not exist.
Requires CMake >= 3.21, C11/C++20 compilers, and Python with the host-only
reference dependencies (`python -m pip install -r requirements-fl03.txt`).
FL01, FL02, FL04 and FL06 reference tests remain stdlib-only.
CMake uses the environment/default generator unless `--generator` is passed.
`--sanitizers` enables ASan+UBSan for supported GCC/Clang, `--config Debug`
changes build type. `--no-benchmark` records a skipped measurement, not a pass.
For a library-only build (no Python/C++ required by this project):

```sh
cmake -S . -B /tmp/fl01-library -DVCLP_FN_BUILD_TESTS=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/fl01-library --config Release
```

This standalone build does not replace the repository-pinned host suite.
The target math-library/ELF import policy, ARM ABI, FPU mode and timing are separate.
No external algorithm libraries are needed for FL01. Evaluate suitable existing
libraries (license, allocations, numerical profile, WCET and build portability)
before adding generic matrices/FFT/estimators in future increments.

## API contract

Each function below exists in both `_f32` and `_f64` forms. `T` denotes the
matching native floating type. All scalar arguments are passed by value.
Status is `vclp_fn_status_t` (int32_t); it is NOT `vclp_status_t` from the
Application ABI. Output pointers must address writable, aligned live objects
of the declared type. NULL is rejected. Other invalid pointers are caller UB,
not something a freestanding library can validate. Output may be the scalar
variable used as a by-value input. Hysteresis state and output must not overlap;
actual overlap is rejected before reading/writing them. Independent state
instances are reentrant; caller must serialize access to a shared instance.
No state serialization format is defined; never persist raw struct bytes as a
cross-target format.

| Status | Meaning |
|---|---|
| `VCLP_FN_OK` (0) | Output/state committed |
| `VCLP_FN_INVALID_ARGUMENT` (-1) | NULL required pointer or forbidden state/output overlap |
| `VCLP_FN_NONFINITE` (-2) | Nonfinite numeric input or initialized state configuration |
| `VCLP_FN_DOMAIN` (-3) | Finite invalid range, policy, threshold, initial bit, or denominator |
| `VCLP_FN_OVERFLOW` (-4) | A checked arithmetic result is nonfinite |
| `VCLP_FN_NOT_INITIALIZED` (-5) | Zero-initialized state used before successful init |

On any non-OK return, supplied valid state and output are unchanged. No
implicit reset, fallback, saturation on invalid inputs, or NaN-as-value
convention. Stateless calls validate output pointer, finite numeric inputs,
then domains, then arithmetic. Hysteresis step/reset validate pointers (and
step overlap), then initialization marker, then state config/value; step next
validates input. Init validates pointer, finite thresholds, then domains.
Corrupt initialization markers other than 0 or 1 and state bits >1 are domain
errors; arbitrary uninitialized storage must not be read. Init does not read
prior state; successful re-init replaces config and state. Failed init leaves
prior bytes unchanged. Reset keeps thresholds and sets the explicit bit.

| Function (`vclp_fn_` prefix) | Semantics / parameter order |
|---|---|
| `clamp(x, lo, hi, out)` | Inclusive [lo,hi]; lo==hi allowed; lo>hi rejected |
| `lerp(a,b,t,out)` | Convex interpolation, t in [0,1], no extrapolation; preserves numerical endpoints |
| `bilerp(z00,z10,z01,z11,tx,ty,out)` | X blends z00→z10 and z01→z11, then Y blends results; weights in [0,1] |
| `normalize(x,lo,hi,policy,out)` | (x-lo)/(hi-lo), lo<hi; reject or clamp outside input range |
| `map(x,in_lo,in_hi,out_lo,out_hi,policy,out)` | Normalize then lerp; decreasing or constant output range allowed |
| `deadband(x,half_width,out)` | Continuous symmetric zero-centered deadband; zero inside ±half_width, signed excess outside; width>=0 |
| `safe_div(n,d,min_abs_d,out)` | d!=0 and abs(d)>=min_abs_d>=0, equality allowed; no default value |
| `wrap_rad(angle,out)` | Represented-radian modulo in [-pi,pi), pi constant per profile |
| `wrap_deg(angle,out)` | Degree modulo in [-180,180) |
| `gain_offset(x,gain,offset,out)` | Rounded multiply followed by rounded add, checked product and sum; not FMA |
| `hysteresis_init(state,lower,upper,initial_bit)` | lower<upper, bit 0/1; initializes or reinitializes |
| `hysteresis_step(state,x,out_bit)` | x>=upper sets 1, x<=lower sets 0, interior retains bit |
| `hysteresis_reset(state,initial_bit)` | Initialized state required; explicit bit, config retained |

All numeric inputs, even unused interpolation endpoints, must be finite.
Range policy is `VCLP_FN_REJECT` (0) or `VCLP_FN_CLAMP` (1); others rejected.
Generic interpolation operates on caller values only: do not use it to bypass
the authoritative runtime `param_lookup` / task snapshot / calibration history.
`gain_offset` is arithmetic only; AR51 Quality, Fallback and revision handling
are FL07/FL08 work. No silent replacement of an invalid real sample.

### Floating-point profile

Assume IEEE-754 binary32/binary64, round-to-nearest ties-to-even, nontrapping
exceptions, gradual underflow (no FTZ/DAZ), no excess evaluation precision,
no reassociation and no contraction for multiply/add. Supported build flags
are strict FP (`/fp:strict` or `-fno-fast-math -ffp-contract=off`). The library
checks float shape at compile time. No runtime FPU mode changes/checks; target
must establish these assumptions. Do not mix with fast-math/LTO reoptimization
that invalidates checks. FP flags and `errno` are not preserved or used as
status; overflow/underflow may set them. Quiet NaN and ±Inf return NONFINITE;
signaling NaN with traps enabled is outside contract. Rounded finite results,
including subnormals or underflow to zero, are accepted. Overflow means a
checked result rounds nonfinite; it is not an arbitrary-precision range test.
`gain_offset` can reject an overflowing product even if exact affine result
would be finite. Signed zero is numerically zero; wrap and the interior of
zero-centered deadband canonicalize +0, no universal sign-of-zero promise.

Interpolation avoids an overflowing endpoint difference for opposite signs;
normalization scales opposite-sign ranges near maximum magnitude. They are
not correctly-rounded exact-rational algorithms: cancellation and extreme
scale ratios can lose accuracy, especially when a rounded normalized weight
underflows before mapping. Use explicit physical range admission if the
application needs a tighter bound. Wrap uses `fmod[f]` on the represented
period (2*pi in the selected type); for large accumulated angles this is not
high-precision reduction against true mathematical pi. Prefer bounded phase
accumulation when physical angle accuracy matters. If rounding gives the
upper half-open endpoint it maps to the lower endpoint. `fmod` latency is
input- and toolchain-dependent; no constant-time/WCET claim.

### C usage (e.g. brake pressure, pedal calibration, torque limits)

```c
#include <vclp/functions/functions.h>

vclp_fn_status_t pressure_bar(float volts, float *bar) {
    return vclp_fn_map_f32(volts, 0.5f, 4.5f, 0.0f, 250.0f,
                           VCLP_FN_REJECT, bar);
}

/* Call init in lifecycle init, step only on admitted fresh measurements. */
vclp_fn_status_t pump_request(vclp_fn_hysteresis_f64_t *state,
                              double temperature, uint32_t *request) {
    return vclp_fn_hysteresis_step_f64(state, temperature, request);
}
```

E.g. initialize a pump hysteresis with lower=75, upper=85, initial_bit=0.
Do not confuse invalid input with an output of zero: check return status.

## Evidence and limits

`resources.json` defines source-level resource bounds and unknown target
fields. `tools/run_tests.py` writes `report.json`, `resource-report.json`,
`ctest.xml`, command logs, compiler stack-usage files when available, and
artifact hashes. Benchmarks report distributions of **batch-mean** host time
(including loop/input/accumulation overhead), not distributions of individual
calls or WCET. P99 with 41 batches equals the observed maximum batch mean.
Benchmarks use normal inputs; `fmod` extremes are separately tested for
numerics, not timing. No physical target execution in FL01.

The 2,560 checked-in golden vectors (1,280/profile) are independently produced
by exact Python rational arithmetic over quantized inputs (stdlib `Fraction`,
seed 42). Conversion of rational results to f32 via f64 can double-round at
rare ties; tests use stated operation-scaled tolerance rather than claiming
bit-exact correctness. Exact and extreme cases separately exercised in C.
Generator reproducibility is tested. No NumPy/SciPy requirement for this
increment. Test C checks remain active in Release. The C++ consumer is a
separate native link, not an ABI change. Host toolchain and hashes are recorded.
AC-1.12-01 is only partially evidenced by FL01; REG-16 and physical G4 remain
unexecuted. Do not update central acceptance manifests to passed on FL01.
