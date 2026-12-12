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
| WP2.03 / AMP-001–003 | PARTIAL supporting mixed AMP hardware evidence | RT-A Linux on two cores plus RT-Thread on CPU2 boots, RPMsg link up. Target three independent RTOS instances, isolation, load and reset tests remain open. |
| WP2.04 / HW-005–007 | PARTIAL supporting factory-Linux evidence | All four Ethernet links up concurrently; two disabled CAN DT nodes per board. Verify simultaneous CAN/MAC operation, pinmux, PPS/timer, debug, watchdog, clock, IRQ and DMA under target firmware. |
| WP1.05 / WP2.09 / WP2.11 | Target ABI open | A7/AArch64 compilers and confirmed BSP/ABI profiles. Host C/C++/Rust layout applies to this host only. |

The factory-Linux and mixed AMP tests are physical functional evidence, not formal
HW/AMP acceptance. RT-A has been flashed with the Pi-specific AMP reference;
no target triple-RTOS, CAN electrical tests, combined-load qualification or
vehicle runs have been performed. The four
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

Current P0 gates (2026-12-13): verify physical WSL storage and implement minimal
Linux-free startup. Physical MaskROM access, RAM recovery loader, sampled raw
reads and return to factory already observed. Separate mixed AMP build, normal
Loader firmware write and first Pi-specific AMP boot PASS. RT-Thread CPU2 and
Linux CPUs0/1 boot, RPMsg link established; interactive/data-path smoke test
next. Factory restore, MaskROM write, full offline backup qualification, target
triple RTOS and formal acceptance remain open. GMAC1 appears as eth0 with link
flaps; defer Ethernet tuning until the relevant peripheral work package. See
living register for evidence and exact limits.
