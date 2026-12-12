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
| WP2.02 / HW-003–004 | Factory boot/access observed; formal tests open | Full runner PASS operator-reported; review local evidence and validate progress revision; obtain pinned BSP/image, clean build, original backup, UART/JTAG and supported flash/recovery tools; prove recovery. |
| WP2.03 / AMP-001–003 | Bench blocked | WP2.02 and an AMP-capable BSP, isolated fixture and evidence for independent runtimes, memory/IRQ separation, load and reset behavior. |
| WP2.04 / HW-005–007 | PARTIAL supporting factory-Linux evidence | All four Ethernet links up concurrently; two disabled CAN DT nodes per board. Verify simultaneous CAN/MAC operation, pinmux, PPS/timer, debug, watchdog, clock, IRQ and DMA under target firmware. |
| WP1.05 / WP2.09 / WP2.11 | Target ABI open | A7/AArch64 compilers and confirmed BSP/ABI profiles. Host C/C++/Rust layout applies to this host only. |

The manual factory-Linux test is physical functional evidence, not formal
HW/AMP acceptance. No flash, recovery, CAN electrical tests, target firmware,
combined-load qualification or vehicle runs have been performed. The four
exclusive User cores, 500 µs CAN requirement and logging independence remain
acceptance requirements. No work package is closed by this report.

## IBN-03 SDK acquisition — P0 blocker (2026-12-12)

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
