# BUILD-011D-01 R02 result / 011D-02A SDK archive dependency gate

Operator result JSON: SDK GCC/G++ 10.2.1 20201103, ARM static runtime
relocatable build PASS after scalar-bit-cast fix at 5998259c4622d5db84a75171bfb89c1d2bd46887.
Reported object SHA256 615e6d7d562fc2d244f00f92a5841d8f38e62cde6a318d5bd4812fb4cca0af58,
27 undefined symbol lines. Actual object, undefined list, host result and
full logs not received. Target execution, RTOS integration, project
activation and host selfcheck not established by this JSON.

audit_011d_link.py uses the exact input digest, SDK ARM flags and compiler
multilib archive lookup. A second relocatable link with grouped libstdc++,
libsupc++, libgcc, libc, libm records which dependencies resolve, new
dependencies, map, demangled undefined symbols, TLS section/relocation
indicators and optional comparison against the archived 011C Core1 global
symbol list. No nosys stubs, no changes to SDK or target. Archive resolution
is not final linking, ABI compatibility or correct RTOS TLS/heap/exception
semantics. Existing 011C Core1 config has RT_USING_HEAP, RT_USING_FPU,
RT_MAIN_THREAD_STACK_SIZE=2048, no demonstrated C++ runtime support.
Require actual link results before selecting platform adapters and memory
budgets. Do not equate missing baseline symbol with absent SDK implementation.

Local Python 3.13 tests: 2/2 PASS (global symbol filtering and actual
native GCC/ar/nm relocatable archive resolution introducing a new platform
dependency). Local initial test invocation outside the expected source tree
failed importing build_011d01; rerun in correct directory passed. ARM SDK
audit, full runtime regression, plan validator, CI and physical run not
executed here. RT-A unchanged. No WP closure.
