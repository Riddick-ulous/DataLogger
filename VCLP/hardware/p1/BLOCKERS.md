# P1 evidence and blockers

The selected architecture names two RK3506B RT nodes and one RK3576 Linux node.
The parts below are planning candidates from ARCH-001 pp. 3 and 25 and the
local board profile. This checkout and Cloud host provide no board, fixture,
schematic revision, procurement record or instrument log.

| Role | Candidate and reference | Open evidence |
| --- | --- | --- |
| RT A and RT B | Luckfox Core3506 (RK3506B), preferred 8 GB eMMC. [Vendor page](https://wiki.luckfox.com/Core3506/) | Exact orderable SKU and revision, schematic/pinout and power, BSP commit and recovery tooling. |
| Linux | Luckfox Core3576, ≥4 GB RAM. [Vendor page](https://www.luckfox.com/EN-Core3576) | Exact orderable SKU, carrier, power, BSP commit, storage and simultaneous interfaces. |
| Linux alternative | [NanoPi M5 candidate](../board_profiles/RK3576_NANOPI_M5.md) | SKU, power, device tree and compatibility measurements. |

| WP | Status | What unblocks the acceptance test |
| --- | --- | --- |
| WP2.01 / HW-001–002 | Open inventory | Obtain exact orderable variants, board-level sources and BSP provenance. Verify pin routing rather than inferring it from the SoC. |
| WP2.02 / HW-003–004 | Bench blocked | RK3506B boards, exact BSP/image and supported flash/recovery tools, PSU and UART/JTAG fixtures. |
| WP2.03 / AMP-001–003 | Bench blocked | WP2.02 and an AMP-capable BSP, isolated fixture and evidence for independent runtimes, memory/IRQ separation, load and reset behavior. |
| WP2.04 / HW-005–007 | Bench blocked | Board pinmux, clock, IRQ and DMA evidence plus simultaneous interface fixtures. Identify CAN1/2, both MACs, PPS, timer, watchdog and debug routing per board. |
| WP1.05 / WP2.09 / WP2.11 | Target ABI open | A7/AArch64 compilers and confirmed BSP/ABI profiles. Host C/C++/Rust layout applies to this host only. |

No bench or vehicle runs were performed. The four exclusive User cores,
500 µs CAN requirement and logging independence remain acceptance requirements.
