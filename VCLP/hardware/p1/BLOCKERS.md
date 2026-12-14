# P1 evidence and blockers

The selected architecture names two RK3506B RT nodes and one RK3576 Linux node.
The physical P1 prototype assembly SN#00 now contains two Luckfox Lyra Pi A
development boards. See [SN#00 initial bring-up evidence](SN00-IBN01-02.md)
and [factory commissioning runbook](../../platform/rk3506/bringup/README.md).
The cloud host itself has no physical fixture.

| Role | Candidate and reference | Open evidence |
| --- | --- | --- |
| RT A and RT B | Two Luckfox Lyra Pi A boards, nominal RK3506B, 512 MiB DDR / 8 GB eMMC class, inventoried under factory Linux | Exact PCB revision, silicon suffix, board-specific schematic/pinout and supply, BSP commit and recovery tooling. |
| Linux | Luckfox Core3576, ≥4 GB RAM. [Vendor page](https://www.luckfox.com/EN-Core3576) | Not yet present; exact orderable SKU, carrier, power, BSP commit, storage and simultaneous interfaces. |
| Linux alternative | [NanoPi M5 candidate](../board_profiles/RK3576_NANOPI_M5.md) | SKU, power, device tree and compatibility measurements. |

| WP | Status | What unblocks the acceptance test |
| --- | --- | --- |
| WP2.01 / HW-001–002 | PARTIAL physical inventory | Close board revision, schematic match, power, exact BSP provenance and complete pin matrix. Distinct local CID hashes observed; duplicate factory USB/CPU serials require provisioning workaround. |
| WP2.02 / HW-003–004 | PARTIAL physical evidence | Pinned SDK builds, validated RT-A backup, physical MaskROM/RAM loader, normal Loader write and new firmware boot observed. Actual factory restore and formal acceptance remain open. |
| WP2.03 / AMP-001–003 | PARTIAL — native boot/restart and scoped runtime diagnostics HW-PASS | RT-A three independent RT-Thread instances; 96/96 timer-preemptions, 192/192 selected D8 pattern checks, live private/shared and unmapped peer L1 descriptors. Combined load, active fault/exception isolation, reset granularity and second RT node still open. |
| WP2.05 / AC-2.05-01, SC-A09 | PARTIAL — uncached/cached SPSC and SGI diagnostics HW-PASS | Four simultaneous SPSC lanes, full/empty, u32 rollover and 65536 records without errors for each mapping; 4096 SGI deliveries, 1024 paired RTT rounds max 18.67 us nominal. Production reset, DMA visibility, combined load and calibration bank retirement remain open. |
| WP2.04 / HW-005–007 | PARTIAL supporting factory-Linux evidence | All four Ethernet links up concurrently; two disabled CAN DT nodes per board. Verify simultaneous CAN/MAC operation, pinmux, PPS/timer, debug, watchdog, clock, IRQ and DMA under target firmware. |
| WP1.05 / WP2.09 / WP2.11 | Target ABI open | A7/AArch64 compilers and confirmed BSP/ABI profiles. Host C/C++/Rust layout applies to this host only. |

Factory-Linux, mixed AMP and native Triple-RTOS smoke tests are physical functional evidence, not formal HW/AMP acceptance. RT-A now runs the native AMP R02 dispatcher and three RT-Thread instances; no CAN electrical tests, combined-load qualification or vehicle runs have been performed. The four
exclusive User cores, 500 µs CAN requirement and logging independence remain
acceptance requirements. No work package is closed by this report.

## IBN-03 SDK acquisition — historical blocker (2026-12-12, resolved below)

Official Drive SDK download hit quota; operator has initiated a folder ZIP
attempt. No verified SDK archive has been received yet. Guide refers to
250815, Drive listing shows 202610 plus checksum; do not assume equivalence.
See [Lyra wiki engineering notes](../../docs/hardware/LUCKFOX_LYRA_WIKI.md).
Vendor documents mixed Linux/RT-Thread and Linux/M0 modes, not AR06's three
independent A7 RT-Thread instances. Exact archive, manifest, compiler and
Linux-free source feasibility are critical-path evidence. No persistent
factory-Linux provisioning planned; only necessary backup/recovery/diagnostic
work proceeds in parallel. WSL2 x86_64 is available; actual distro/build
compatibility unverified. Keep formal test statuses unchanged.

## Current IBN-03/04 status — 2026-12-12

See the [living RK3506 engineering register](RK3506-IBN03-04-REGISTER.md)
for stable finding/issue IDs, evidence index, build provenance, decisions,
source audit and next execution gates. Read it before further BSP work and
update it after each material audit/build/test.

SDK acquisition blocker RESOLVED: archive checksum verified, SDK 202610
locally reconstructed, 45/45 manifest revisions verified; Ubuntu 22.04.5
and both vendor compilers exercised. U-Boot and kernel factory builds and
three separate native non-SMP A7 RT-Thread builds succeeded. Private ELF
segments and entry points checked; Linux RPMsg reservation remains. Factory
RootFS/packaging success verified in uploaded top-level build logs; local independent factory archive verification reports 6/6 source-copy and 12/12 manifest SHA256 checks OK. Actual binary contents and boot untested. Passive UART boot captures
available. Source review confirms Linux-free U-Boot dispatch and AMP GIC
mechanisms, but the vendor RTOS configuration requires Linux-independent
startup, shared-memory mapping, global resource ownership and handoff work.

RT-A backup acquisition and structural validation PASS: SSH export of full
user area and both boot partitions, triple matching user-area SHA256, stable
write/discard/flush counters, both GPT CRCs and ext4 geometry verified. The
RockUSB factory read path substitutes 0xCC beyond 32 MiB and cannot be used
for a full backup. Bidirectional UART and factory reboot proven. Backup is
post-boot factory state; RPMB and actual restoration are outside this result.

Current gates (2026-12-13): native Triple-RTOS first boot HW-PASS on RT-A. U-Boot verified all three images, PSCI f01/f02 succeeded, core0 handoff succeeded; UART4 reports all three running with local timer ticks and shared heartbeat visibility for 21 groups. See living register for precise evidence and CP15 snapshots. Final package log/hash and original UART log files have not been received. Restart smoke and scoped runtime diagnostics now HW-PASS; power-removal method not independently confirmed. Uncached and cached SPSC diagnostics now HW-PASS on RT-A. SGI doorbell and paired RTT diagnostic now HW-PASS. Next: targeted CAN HAL source review and Core0-only internal loopback candidate, then physical peripheral and active fault/exception and combined-load qualification. Factory restore, MaskROM write, full offline backup qualification, physical WSL storage verification and formal AMP acceptance remain open. GMAC1 link flaps observed under Linux reference, defer to peripheral bring-up. No requirement or acceptance threshold changed.
