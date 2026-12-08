# WP1.06 host application lifecycle foundation

`host.hpp` validates the existing ABI descriptor and runs its native hooks
through load/validate/init/start/step/stop/shutdown/unload. Illegal transitions,
unknown task IDs, duplicate task IDs and unload during execution are rejected.
A hook fault affects only its own `HostApp` instance. No ABI layout changes.

Fault recovery policy, task-safe unload synchronization and dynamic ELF loading
remain open. The public ABI currently leaves `vclp_ctx_t` opaque without an
approved way for a separately compiled native application to obtain the
`vclp_api_v1_t` table. This prevents a native app from publishing through the
approved ABI in the host demonstrator; see the runtime decision request.
`tests/runtime/test_native_host.cpp` connects this lifecycle to the WP1.07
host scheduler and executes three releases of a compiled native hook on one
fixed virtual core. It does not exercise Catalog, Store or Capture I/O.
