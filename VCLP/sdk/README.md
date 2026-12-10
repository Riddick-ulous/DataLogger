# sdk

Reserved for the modules defined by the Master Implementation Plan.

The host ABI draft is in `contracts/abi/vclp_abi.h`, with C++ wrappers in
`sdk/include` and Rust declarations in `sdk/rust`. CTest builds a C
reference application and verifies C/C++ layout, descriptor prefix checks,
guarded exceptions and lifecycle hooks. With Rust 1.85.1 on PATH, it also
compares Rust layout and tests guarded panics. The reference is statically
linked and does not provide production API callbacks, catalog handle
resolution, dynamic loading or code-first extraction. ARM layout requires
separate target evidence.

## Structured calibration SDK supplement

The approved [Calibration paths](../architecture/verification/DR-native-structured-calibration.md)
use the existing scalar accessor for scalars and specify a approved ABI 1.2
append-only profile for locally resident curve/map lookup, bounded
axis/cell reads and optional custom instrumentation. The same document
defines exact C signatures, ILP32/LP64 offsets, generated C++ and Rust
wrappers, numeric behavior, task snapshot and resource contracts.
The public headers expose the ABI 1.2 append at the original 1.1 prefix. Independent
language fixtures and ARM hard-float/cache/WCET acceptance are release gates.
