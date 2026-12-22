# BUILD-011C CAN RX — SDK build evidence and diagnostic service increment

## Operator SDK evidence (2026-12-17)
Evidence directory 011C-BUILD-20261217T205351977Z. All three core builds
and FIT generation report PASS. Original artifact 209174 bytes,
SHA-256 11116480c8d620dc2efda2c1652a9fa6cfa17274586feb100cfc7b9eabf823e0;
canonical FIT 208206 bytes, SHA-256
90c3b8f2c9803fe649776403c9df647da47d20540766dfac03baeedb2abc5fe8.
Core sizes 132880 / 37072 / 37088 bytes. Boot ABI/layout 1/1.
Passive markers found. No actual artifact or SDK review ZIP provided in
this turn; hashes are operator-reported, not independently recomputed
from amp.img. Uploaded fit.json, SDK stdout and image path reviewed.
SDK stdout contains generic "error:" lines despite completed SCons
builds, and application warnings at main.c:1154 (misleading indentation)
and main.c:2818 (missing nonvoid return, all cores). Inspect generated
source, compiler output and control flow before authorizing target run.
Vendor unused-code warnings also present. Build/FIT PASS only;
target_verified=false. No transfer or reboot authorized or performed.

## Read-only CAN service
Existing bench service optionally exposes bounded can-read requests
only for a configured canonical FIT and nonzero RAM boot identity.
Status before/after op5 checks boot, health and firmware. Default
identify-only behavior retained. Readback reports cursor gaps,
local FIFO-service approximate timestamps, unknown ESI and bus load,
not a production ICD-04 stream. No CAN TX or write command.
Host fixtures: 10 new tests, 18 transport, 20 RAM coordinator and
7 owner tests, total 55/55 on Python 3.13.5 using scoped reconstructed
Central modules and pinned local Tools helpers. Real local TCP test
with simulated Classical/FD data; no real target CAN test.
Native Windows execution of new CAN endpoint, full checkout regression,
CI, authenticated Engineering composition and physical RAM deployment
remain open. No WP closure. Next: review SDK build sources, operator
approval and qualified physical RAM coordinator path before target run.
