# WP3.08 read-only integration gap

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
