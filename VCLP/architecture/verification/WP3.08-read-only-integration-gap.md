# WP3.08 read-only integration gap

**Current status.** The pinned [read-only patch and build instructions](../../third_party/xcplite/README.md)
now provide gated scalar, generated A2L and bounded DTO paths. Both the
separate UDP test client and xcpclient 4.2.0 ran against the patched binary
on loopback. Read responses and a DAQ DTO matched the same native host
commit and independent MDF reader. Calibration writes, raw-address
modes, unrelated artifacts and commands, and retired boot scalar and DAQ
admission were rejected. Wider network deployment, concurrent active
measurement across boot changes and ARM qualification remain open.

The sections below document the original unpatched candidate investigation.


The pinned XCPlite checkout at `52c3d13f96a64a144e66cdb567e86cfa95dbfb32`
has a usable application-memory callback path. Its `src/xcp_cfg.h` also
enables absolute addressing in the existing address mode combinations.
`src/xcplite.c` handles absolute and application addressing separately
for memory transfer and ODT setup. Rejecting writes in the application
callback alone therefore cannot enforce the approved Catalog boundary.

Keep the endpoint unavailable until a scoped build or adapter can enforce
the same generation, Catalog mapping, authorization and size checks for
all scalar and DAQ paths. Keep calibration commands disabled, protect the
A2L retrieval path and expose only copied committed observations. This work
requires candidate integration and negative tests under the existing
architecture. It does not require reopening the approved ABI.

Next acceptance: independent client tests for connect, A2L retrieval,
scalar and DAQ parity with the same MDF commit, invalid/stale addresses
and rejection of writes across every address mode. Include consumer
admission and loss tests. No independent VCLP XCP client run was conducted
in this increment.

## Continuous runtime integration

`services/standards/committed_measurement.py` now validates scalar and list
reads against the same immutable Catalog-bound commit. The tests use the
Catalog exported by the native fixture's build, check exact scalar length,
address/extension, stale generation and boot invalidation, and compare the
returned bytes with independent MDF readback under a stalled subscriber.
Catalog addresses are object identifiers and never native byte offsets.

The pinned source review also confirmed distinct enforcement points:

- `XcpSetMta` can construct an absolute pointer. `XcpReadMta` and
  `XcpWriteMta` have pointer, segment and application cases. Download,
  short download, checksum and calibration command dispatch must be scoped
  independently of rejecting application writes.
- `XcpAddOdtEntry` decodes an offset. DAQ DTO assembly copies from
  base-plus-offset and does not call `ApplXcpReadMemory`. A DAQ adapter must
  translate exact Catalog bindings at configuration and copy from an
  admitted snapshot, or route DTO packing through the same gate.
- `GET_ID` can select an internal pointer for EPK or a file transfer for
  A2L/ELF. Any enabled artifact response requires a fixed generated-artifact
  allowlist and separate bounds checks. No generic pointer or file-upload
  address may remain reachable after such a command.

The in-process measurement gate is wired to live host observations.
XCPlite transport is still unavailable. No XCP client results are claimed.
