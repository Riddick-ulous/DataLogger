# BUILD-011D-01 — first static application/runtime build gate

First real application component on the existing ABI 1.2; no alternative
runtime is introduced. One fixed bench profile compiles a standard DLC8 DBC
signal with Central's Catalog and runtime binding compiler. The same C source
uses `vclp_get_api_v1`, snapshot read, scalar parameter read and staged publish.
`StaticGainSlice` composes Central's `RxRoute`, `Store`, `StaticLoader`,
`BatchRing` and `StoreReceiver`. One dispatch owner, latest-input coalescing,
no actual IPC or RT scheduling yet. Parameter updates go through the existing
prepare/activate snapshot boundary. Full hardware admission/manifest and
production deadline verification remain separate.

The host selfcheck injects a fixture CAN frame (not physical traffic), decodes
raw 40 to physical 11.0, executes the actual C application to 22.0, changes gain
2 to 3 through runtime parameter banks, then expects 33.0 for the next frame.
It checks unmatched and truncated input, no output before a usable input,
failed deadline commit, duplicate frame rejection, no repeated publication,
metadata, wrong parameter revision and lifecycle shutdown.

From `VCLP/` under WSL/Linux (fresh output directories):

```sh
python3 platform/rk3506/bringup/build011d/build_011d01.py --mode host --out /tmp/011d-host
python3 platform/rk3506/bringup/build011d/build_011d01.py --mode arm --out /tmp/011d-arm
```

The ARM command uses the same SDK GCC path as the previous AMP builders. It
compiles the actual C++ runtime and application then attempts a relocatable
link; it reports remaining undefined symbols (TLS, C++ exception/allocator,
atomic and other dependencies). It does not claim RT-Thread compatibility,
a final ELF, an AMP FIT or a firmware-ready runtime. The existing runtime is
C++20 and currently includes host TLS, dynamic initialization and exception
support. A real port must qualify those facilities, stack/heap bounds and
cross-core synchronization before integration; do not strip/replace these
behaviors silently. An SDK compiler incompatibility is a legitimate build
result. Do not patch Central or override ABI to make the gate pass.

Local evidence in this increment: original Central ABI header fetched in
base64 and verified against Git blob 2ec5accd2e64576249f2fb0159785b39c89a6072.
C11 app/ABI-call fixture executed on GCC 14.2.0 with UBSan; normal result,
gain change, source metadata, stale/error input, parameter error, nonfinite
result, wrong generation/type/quality, publish failure, ABI version/table
size and lifecycle checked. Local fixture header uses the expected scalar
tokens (not generated on the local partial checkout). The identical app
cross-compiled with Clang 17 `arm-none-eabi`, Cortex-A7 ARM hard-float, ELF32
EABI5; only unresolved symbol `vclp_get_api_v1`. Actual SDK GCC C++ runtime
build and full Central runtime host execution are separate gates, not inferred
from the ABI fixture. No firmware transfer, reset, flash or CAN transmission.
