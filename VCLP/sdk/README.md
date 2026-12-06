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
