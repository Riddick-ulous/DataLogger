# RK3506 P1 — IBN-03/04 engineering register

Last consolidated: 2026-12-12. Scope: SN#00 RT-A/RT-B, SDK 202610, WP2.01–2.04. Read before further BSP discovery or implementation. This is a living evidence/issue register, not a new architecture specification or acceptance report. Existing AR/IR/ICD and WP tests govern. See [factory baseline](SN00-IBN01-02.md), [blockers](BLOCKERS.md), [commissioning runbook](../../platform/rk3506/bringup/README.md).

## Maintenance contract

- Stable IDs; update existing entries rather than rediscover/duplicate. Retain resolved entries with resolution, date, evidence, and implementation commit. Add new items only if materially distinct.
- Distinguish HW-OBS (physical factory observation), OP-REPORT (operator report), SOURCE (reviewed source), BUILD (compiler/linker output), STATIC (artifact report), DESIGN (proposal), OPEN, FAIL and target HW-PASS. No source/host/static pass implies target pass.
- After every material audit, build or hardware test, record findings, exact source paths/symbols, evidence filenames/line ranges, provenance, open questions, next action, and blockers. Keep original vendor SDK, raw captures, identity data, binaries and private host/network details outside Git. Store sanitized summaries here; do not copy vendor source wholesale.
- Explicit decisions only change architecture via existing approval/ADR process. Draft approaches below remain draft. Do not close a WP solely from this register.

## Confirmed decisions and constraints

- AR06: 3 independent non-SMP RT-Thread A7 instances per RK3506B. Core0 system (CAN, dual Ethernet, time, capture, management), Core1/2 exclusive user runtime/private stores. No Linux on production RT node. M0 optional. Linux factory is diagnostic/reference only; no persistent factory provisioning effort.
- Preserve the 500 us CAN-to-local/remote user-store contract, 4 simultaneous native CAN-FD buses at 1/4 Mbit/s, independent logging, shared SPSC ABI and time requirements. No performance qualification yet.
- RT-A first development target, RT-B reference. No intentional flash until exact board/storage identification, original backup and recovery path verified. Do not presume independent core reset.
- Minimal AMP milestone first: private memory, local timer/scheduler, actual MPIDR, independent heartbeat, then IPC and peripherals. No final memory allocation or UART pin assignment inferred from EVB.
- SDK stays outside VCLP repo; isolate future patches/builds from manufacturer baseline; preserve reference build before switching configs. Use local legacy Python2 explicitly, leave default Python3 intact.

## Evidence index (local operator archives)

SDK reports are under Evidence/SDK/RK3506-202610 on engineering storage (not Git); filenames below identify original evidence. Line numbers refer to uploaded text reports, not necessarily native source line numbers. Hardware raw reports are retained locally under SN00. Original SDK SHA-256: 74f1379cbf4968f566b3a5385010ead076cc65bbee838b83e72a5f996494b3c9.

| Evidence | Content / disposition |
|---|---|
| Archive cleanup plan/journal | 81/81 moves, 41/41 firmware extractions, no errors; manufacturer SDK hash matched, according to uploaded journal review. |
| sdk-202610-archive-contents.txt; dl-archive-contents.txt; repo-sync.log; sdk-discovery.txt | SDK distributed as .repo only, 3832 archive entries, local checkout, cache present. |
| sdk-revisions.txt; toolchains.txt | 45/45 manifest HEAD checks PASS, GCC Linux 10.3.1 and EABI 10.2.1 executable. |
| bsp-audit.txt | Paths, configurations, AMP ITS, HAL drivers. |
| amp-source-audit.txt | RTOS build/config/linker, board init, mk-amp/mk-buildroot and U-Boot dispatcher. |
| build-001-uboot.log; build-001-uboot-attempt02.log; build-001-artifacts-v2.txt | Initial Python2 check fail, retry BUILD PASS, artifact/config evidence. Original artifacts.txt used wrong rockdev path. |
| build-002-kernel.log | Kernel/FIT build succeeded, nonfatal DT warnings. |
| build-004-rtthread.log; build-004-memory-audit.txt | Three vendor non-SMP images; static ELF evidence. Artifact directory BUILD-004-20261212-174633 retained locally; raw ELFs not independently inspected here. |
| amp-startup-audit.txt | GIC HAL, topology, CMSIS and HAL review. |
| amp-rtthread-startup-audit.txt | Actual Cortex-A startup/vector/IRQ/MMU, RK3506 soc.h, HAL/BSP and RK3308/RK3562 comparative code. |
| build-003a-rootfs.log; build-003b-firmware.log; build-003-archive.log | BUILD/STATIC evidence reviewed: RootFS and update packaging succeeded; archive source/copy checks 6/6 and complete manifest checks 12/12 OK. Full artifact bytes/hashes not independently received. |

## Baseline and completed investigations

| ID | Evidence level | Finding |
|---|---|---|
| BASE-01 | HW-OBS | Both factory Linux boards boot, three A7, 512 MiB DDR, 8 GB class eMMC, four 100M full-duplex links; 48/48 sequential light-load pings. See IBN01-02 for details. Not RTOS timing qualification. |
| BASE-02 | OP-REPORT / HW-OBS | CH347 cross-channel loopback reported 6/6 PASS at 9600/115200/1500000, 240 bytes each; same-channel loopback failed. Passive UART boot captures A/B at 1.5 Mbaud, no adapter TX/VCC. BootROM not observed. Factory OTP ECC warnings and backup GPT repair message noted; no deliberate flash, do not claim absolutely unchanged storage. |
| BASE-03 | BUILD | Ubuntu 22.04.5 WSL2 x86_64, 12 logical CPUs, 11 GiB RAM, 3 GiB swap; native Linux filesystem. Physical VHD location not independently confirmed. |
| BASE-04 | STATIC | SDK archive checksum verified; extracted 3.1 GiB, reconstructed ~11 GiB. Manifest luckfox_linux6.1_rk3506_release_v1.5_20260817.xml. Local repo sync -l needed explicit python2.7 (Python3.10 formatter missing); U-Boot check needed python2. No global default change. Buildroot cache unpacked per operator report; completeness open. |
| BASE-05 | STATIC | 45/45 revisions matched manifest; RTOS 3837973205fb, HAL ca3206fcef47, U-Boot f2a7bbcf5c92, Linux 1e631165ecec, device d0ba3ec03793, buildroot 48b41188a3a7, rkbin 32ccaf811ae7 (prefixes, full manifest/revision report authoritative). |
| BUILD-001 | BUILD / STATIC | Factory luckfox_lyra_pi_buildroot_emmc_defconfig, rk3506_luckfox + rk3506b_luckfox. U-Boot/SPL/TPL/FIT/loader built; CONFIG_AMP not set. Output is output/firmware, not rockdev. uboot.img SHA256 fb660fa92313cd658b9994bf921b0f4df1850874e57ded032c5b97455a050f7f. No flash. |
| BUILD-002 | BUILD | Kernel 6.1, rk3506_luckfox_defconfig / rk3506b-luckfox-lyra-pi.dts; output/firmware/boot.img linked to zboot.img; 3m49s. Display graph warning and missing io-domains message nonfatal, electrical verification open. |
| BUILD-004 | BUILD / STATIC | 3/3 separate RT-Thread 4.1.1 ELFs, ARMv7-A EABI5 hard float, no SMP, Cortex-A7 NEON/VFPv4, vendor -O2/-ffast-math. Same vendor config, different CUR_CPU and private base; not runnable together as-is. See table below. |
| SRC-01 | SOURCE | rtos/bsp/rockchip/rk3506-32/build.sh accepts 0/1/2/all; rtconfig.py CUR_CPU=0 -> CPU0, 1 -> PRIMARY_CPU, 2 -> CPU2. SCons generates linker and map. Factory evb1 configuration is mixed Linux/RTOS, not final Lyra Pi BSP. |
| SRC-02 | SOURCE | u-boot/drivers/cpu/rockchip_amp.c: brought_up_all_amp optional Linux node, loadables loop, PSCI secondary start, direct AArch32 boot-core entry after cleanup_before_linux. Linux-free dispatch exists in source; actual invocation/MPIDR/secure-state and FIT layout not proven on board. |
| SRC-03 | SOURCE | HAL_GIC_Init uses irqConfig.cpuAff and actual MPIDR to choose global distributor owner; other cores initialize local interface. HAL_GIC_WAIT_LINUX_INIT_ENABLED suppresses explicit AMP route configuration. See amp-startup-audit.txt 1032–1240, 1243–1261, 1578–1612. |
| SRC-04 | SOURCE | RK3506 soc.h: GICv2, 3 A7, affinity 0xf00/01/02 from CPU_GET_AFFINITY, 64-byte cache line constant. CNTPNS_IRQn=30 (PPI), CAN0/1 IDs 77/78, MAC0 98–101 and MAC1 102–105. Source matches factory CAN/MAC observations; not verified RT routes. amp-rtthread-startup-audit.txt 1803, 1840–1878, 1986–2037. |
| SRC-05 | SOURCE / STATIC | Actual RTOS startup candidate rtos/libcpu/arm/cortex-a/start_gcc.S: _reset -> stack setup -> copy/zero tables -> private MMU -> rtthread_startup; vectors from vector_gcc.S; SMP wait path conditional and excluded in non-SMP. ELF symbols support this; full live section map/disassembly still needed for exact linkage. CMSIS SystemInit not to be assumed as active startup. Latest audit 63–232, 543–583; map excerpts 4640–5092 mostly discarded sections. |
| SRC-06 | SOURCE | RTOS mmu.c builds 4096-entry, 16 KiB aligned first-level table using 1 MiB sections, sets DACR 0x55555555, sets TTBR via rt_cpu_tlb_set, enables MMU and caches. Default non-SMP map private NORMAL_MEM + RPMsg UNCACHED_MEM + device range, no explicit vendor SHMEM mapping in RK3506 board_base.c. RK3308/RK3562 comparative maps do include SHMEM. Latest audit 1208–1264, 4602–4620, 3804–3816, 4346–4357. |
| SRC-07 | SOURCE | Non-SMP HAL IRQ wrapper rt_hw_interrupt_init sets VBAR and clears private ISR table; not a second distributor init. get_irq masks IAR to 10-bit ID, ack calls HAL_GIC_EndOfInterrupt, which also masks. SGI source-token loss risk confirmed in wrapper source; actual trap caller and HW behavior open. Latest audit 925–974, 1310–1313; amp-startup-audit 449–471. |
| SRC-08 | SOURCE | HAL_Init initializes SYS_TIMER (TIMER5 in RK3506 config) and pinctrl when enabled; BSP_Init is empty. RK3506 board_init additionally unconditionally initializes UART3, conditional iomux, GIC, clock init/disable unused, UART registration, heap, board component init. Global init not safe to run on all three unchanged. Latest audit 3203–3205, 3376–3397; amp-source-audit 2920–3030. |
| SRC-09 | SOURCE | Both CAN HAL descriptors g_can0Dev/g_can1Dev and both GMAC descriptors exist. EVB iomux only GMAC0; no board-specific dual MAC/CAN qualification. Latest audit 2420–2438, 2752–2784, 1419–1455. DMA request multiplexing in soc.h 1519–1576. |
| SRC-10 | SOURCE | Vendor RTOS generic timer uses CNTPNS PPI30, runtime CNTFRQ, local CNTPCTL/TVAL. 1 kHz OS tick is not the VCLP 500 us task/latency contract. PPI is per-core, not a routed SPI; vendor TICK route entry is not proof of core assignment. |

### BUILD-004 static details (build-004-memory-audit.txt)

| Core | Entry/private start | Private end exclusive | Binary | .bss | Heap start | Heap bytes | Binary SHA256 |
|---|---|---|---:|---:|---|---:|---|
| 0 | 0x03900000 | 0x03a00000 | 168320 | 49808 | 0x03938290 | 818544 | e980c3e659e7a6219f4c30eeba277bff83fe8322a0b99aa3422032f60455da9d |
| 1 | 0x03a00000 | 0x03b00000 | 168320 | 54912 | 0x03a39680 | 813440 | f572a4d3fd48fef3eb7f410a7095543e5f9877fdf687b886e2c969f968f26bea |
| 2 | 0x03e00000 | 0x03f00000 | 168320 | 52112 | 0x03e38b90 | 816240 | 1dce17ae6bc4cb79fca8bcc4f263232520a905093793c119a7873ee12eabff44 |

Private PT_LOAD each 1 MiB, file size 0x29180, distinct, RWE. MMUTable at base + 0x34000 for each. All additionally reserve same RPMsg PT_LOAD 0x03c00000–0x03e00000 (exclusive), FileSiz=0, MemSiz=2 MiB. No actual ELF occupancy of vendor SHMEM 0x03b00000–0x03c00000. Declared SRAM 0xfff80000/64 KiB is not used by reported load segments. Reported heap includes remaining private memory; not measured runtime free memory. Prior aggregate BSS from size is not actual .bss. Vendor temporary layout only, not VCLP final memory map.

## Open issue / risk register

P0 = next gate/critical; P1 = subsequent qualification; P2 = later improvement. All entries OPEN unless explicitly marked. Earlier conversational AMP-B/R and GIC labels are cross-referenced to stable IDs where useful.

| ID | Priority / state | Finding, next action, closure evidence |
|---|---|---|
| ENV-01 | P0 OPEN | Physical WSL VHD location and free host disk not yet confirmed; inspect Windows Lxss BasePath before large builds. |
| ENV-02 | RESOLVED build | Python formatter / U-Boot python2 check resolved by local Python2 interpreter/packages. Keep original failed and success logs. |
| BUILD-003 | BUILD PASS / archive verification log PASS | Closed build/archive gate 2026-12-12; actual target boot OPEN. 6/6 firmware source-copy hashes and 12/12 complete manifest entries OK in uploaded local log. See BUILD-003 details below. |
| BUILD-005 | P0 OPEN | Vendor AMP reference config rk3506b_buildroot_mmc_amp_defconfig; inspect exact build hooks and final CONFIG_AMP, FIT contents. Current vendor ITS default mixed Linux+Core2, not triple A7. Preserve factory outputs first. |
| HW-01 | P0 OPEN | Exact PCB revision/silicon/power/pin matrix; DT compatible not silicon proof. CAN electrical interface and voltage, PPS, UART pin routing, ETH PHY ownership, no transceivers qualified. |
| HW-02 | P0 BLOCKED / RockUSB export invalid | Measured 0xCC suffix begins exactly at LBA 0x10000 (32 MiB), length 7424 MiB (99.571%); rootfs magic CC CC. Pinned SDK rockusb.c and rockusb.h explicitly implement this exact 32 MiB read limit. Cause strongly established; factory binary not disassembled. Preserve partial export as diagnostic only. Independent read via factory Linux and then consistent offline acquisition of user area plus boot0/1; no flash until gate closed. |
| HW-03 | P0 PARTIAL | RKDevTool 3.31 shows one LOADER device on bench RT-A (operator role assignment); Windows Rockusb Device status OK, VID 2207 / PID 350F. Loader enumeration observed, not MaskROM or restore qualification. Next read FlashID/FlashInfo/ChipInfo/Capability/current storage. No guessed test points, flash command or full erase. |
| HW-04 | P1 OPEN | Factory OTP ECC warning, backup GPT repair, serial discrepancy between earlier inventory and UART boot outputs; retain raw identities local, clarify source/CID enrollment. |
| HW-05 | P1 OPEN | CH347 same-channel loopback failed; cross-channel passed per operator. Passive logs are not TX console qualification. |
| BOOT-01 | P0 OPEN | CONFIG_AMP disabled in factory. Verify dispatcher invocation, FIT loadables, CPU IDs including 0xf00–02 and wrapper MPIDR transformation, image entry/state, overlap against U-Boot/TEE/DDR reserved ranges. Check all payloads before releasing CPUs. |
| BOOT-02 | P0 DESIGN | Explicit cold/warm boot handshake initialized by boot owner before starting secondaries; core0 global init then release core1/2, bounded waits and fail closed. No stale READY accepted. Determine safe handoff cache/barriers and failure observability. |
| BOOT-03 | P0 OPEN | AArch32 startup mode/IRQ masks/cache/TLB/VBAR timing; _reset cps SVC does not by itself prove early IRQ/FIQ masked or correct HYP transition (ARCH_ARMV8 conditional). VBAR initialized later. Review disassembly/trap entry and U-Boot/PSCI state, test fault capture. |
| BOOT-04 | P0 OPEN | PRIMARY_CPU macro on core1: identify actual uses, do not assume owner semantics; trace selected startup symbols not just source filenames. |
| GIC-01 | P0 OPEN | Remove Linux-wait dependency in VCLP-specific config, single distributor owner core0. GIC_DistInit secondary waits unbounded on CTLR; per-IRQ route/prio checks timeout but return no failure; owner enables distributor before final routes. Add explicit ready barrier and bounded failures; verify actual route/readback, PPI delivery independently. Former AMP-B01/GIC-01..04. |
| GIC-02 | P0 OPEN | Common SPI ownership table on all images, no uncoordinated RMW/priority changes; vendor UART/I2C/GPIO/mailbox routes target core2, incompatible with system-core ownership. PPI30 banked, separate from SPI routing. Verify secure group ownership from OP-TEE, no blanket writes to secure IRQs without audit. |
| GIC-03 | P1 OPEN | SGI IAR token lost in non-SMP wrapper and HAL EOI mask; trace rt_hw_trap_irq then preserve full token for EOIR, handle spurious IDs, validate bidirectional repeated SGIs from each source. Avoid SGI for initial heartbeat until qualified. |
| CLK-01 | P0 OPEN | HAL_Init touches shared TIMER5 and pinctrl; board clock init and unused gates/global UART3/IOMUX occur on all cores. Split global/local initialization, guard component auto-init, verify timer/clock/IRQ behavior and no duplicate peripheral init. BSP_Init empty in SDK. |
| CLK-02 | P1 OPEN | Static SystemCoreClock 816 MHz in CMSIS candidate vs factory boot frequency reports; actual RTOS frequency, timer counter/frequency and drift need measurement. Verify HAL_DelayUs dependency on shared SYS_TIMER before bounded waits. |
| MEM-01 | P0 OPEN | Add explicit shared handshake/IPC mapping; no SHMEM mapping in RK3506 vendor non-SMP table; remove Linux RPMsg config, linker segment and unconditional mapping intentionally (disabling feature alone insufficient). Preserve temporary private layout for minimal test if safe. |
| MEM-02 | P0 OPEN | ACTLR.SMP bit in start_gcc.S only set under RT_USING_SMP; hardware coherency bit is distinct from RTOS SMP policy. Determine actual inherited ACTLR and required coherent behavior; do not enable RT_USING_SMP. Verify attributes, cache/TLB maintenance, barriers, 32-bit atomics and warm boot. First handshake can use explicitly mapped uncached memory after audit. |
| MEM-03 | P1 OPEN | Verify isolation (unmapped peer memory/negative access test), linker/runtime stack and heap high water, DMA/cache effects, SRAM usage. RWE segments and privileged code are not security boundary. Do not freeze final allocation yet. |
| RT-01 | P0 OPEN | Minimal per-core firmware: no Linux RPMsg/tests, no duplicate console, no unnecessary peripherals. Local generic timer/scheduler, actual MPIDR, per-core heartbeat slots. Diagnostic path: owner-only verified UART, shared heartbeat; no guessed pin mapping. |
| RT-02 | P1 OPEN | 1 kHz tick not 500 us scheduling/latency evidence; measure high-resolution timer, scheduling jitter, FPU context and IRQ latency. Compiler -ffast-math implications to review before native numerical runtime integration. |
| RT-03 | P1 OPEN | Vendor warnings: incompatible callback/init signatures, const loss, missing return, unused variables; nonfatal git ret 1 version probe. Triage retained components, fix only relevant paths, preserve evidence. |
| PER-01 | P1 OPEN | CAN-FD both descriptors, DMA mux conflict and dual GMAC descriptors exist; EVB1 only GMAC0 pinmux. Check actual board routing, clock/reset/DMA, drivers compiled vs active, all four bus load and two MAC simultaneous. |
| PER-02 | P1 OPEN | PTP timestamp/clock sync, watchdog/reset scope, storage and eMMC fallback, M0 supervisor optional; no target evidence. |

## Next execution gates

1. BUILD-003 build/archive gate completed, full logs reviewed. Preserve archived factory reference; before any further substantial WSL build verify physical VHD location. No target acceptance claim.
2. Back up original flash and establish recovery with RT-A only; RT-B stays reference. In parallel use targeted read-only source/linked-code checks (not repeat full SDK discovery): actual trap/CP15 routines, selected linker sections/disassembly, PRIMARY_CPU/CPU0/CPU2 uses, HAL clock/timer ownership and boot dispatcher call path.
3. Build unchanged vendor AMP reference separately, inspect FIT/ELF and loader configuration. Prepare versioned minimal VCLP BSP patch series, not in-place edits without provenance. Start with one core, then two, then three under controlled fixture; check actual MPIDR, timer-driven scheduler, monotonic heartbeat and private addresses for each. Cold/repeated boot and timeout/failure tests. Preserve UART evidence.
4. Only then qualify memory/IPC, peripheral ownership and physical timing/combined load. Do not advance formal WP status without actual acceptance evidence.

No new AR/IR/ICD decision or formal WP closure by this consolidation. No target firmware flashed. No plan-validator run in this documentation-only connector change (no execution of local repository available).

## BUILD-003 completed evidence — 2026-12-12

- RootFS: Buildroot 2024.02, factory defconfig unchanged; session 17:52:37, firmware session 18:45:36 local (~53 min between session starts). Final build_buildroot and build_rootfs succeeded (build-003a-rootfs.log 1849–1850). Internal Buildroot GCC 12.4.0, glibc 2.38; separate from vendor kernel/U-Boot GCC 10.3.1 and RTOS GCC 10.2.1. 136 unique names with Installing to target and 79 with Installing to host directory in progress log (not a complete SBOM).
- Cache qualification: eight Downloading stage messages (bzip2, iptables, ca-certificates, dhcpcd, ethtool, popt, librsync, rsync); do not infer actual network downloads or offline cache completeness. Nonfatal forced -j12 jobserver warnings and ldconfig missing ld.so.conf / non-ELF GDB Python helper (1844–1845); new issue ROOTFS-01 P2, review only if diagnostic Linux runtime affected. No fatal failure in supplied top-level logs; nested build logs not reviewed.
- Packaging: afptool 2.27, rkImageMaker 2.23; CRC and MD5 generation reported successful. Package contains parameter, loader, uboot, boot and rootfs (build-003b-firmware.log 89–138). No claim of independent package CRC/MD5 verification.
- Archive: Firmware/RK3506/Reference/Self-Built/202610-Factory-Lyra-Pi-eMMC on engineering storage, 518 MiB reported; MiniLoaderAll.bin 263 KiB, boot.img 7.8 MiB, rootfs.img 247 MiB, uboot.img 4 MiB, parameter.txt 344 B, update.img 259 MiB; sdk/uboot/kernel/buildroot configs and manifest.xml present. Symlinks dereferenced into independent files. All 6/6 source-to-copy SHA256 checks and 12/12 complete archive checks reported OK (build-003-archive.log 22–66). Hash manifests remain local; actual firmware bytes not received. Factory image is newly built reference, not backup of installed flash.
- Evidence file SHA256 (uploaded log bytes): build-003a-rootfs.log a17cec3198602b959c661969a856df064d8369f1a4c2fb6066d61c98f41f08c8; build-003b-firmware.log 99d29cda33d9d9353cd115246b8b59e9fc7a76d581853b61c84cbbb0d7e9a93d; build-003-archive.log 4c8281f912a0922faab312fd423a5fbcd782ac3a9eee87f88767ad7c555d65bc.
- Next: HW-02/HW-03 read-only RockUSB enumeration and flash geometry/capability check on RT-A only. Vendor Lyra flashing instructions https://wiki.luckfox.com/Luckfox-Lyra/Getting-Started/Image-flashing/ document BOOT held during USB connection; actual Loader vs MaskROM state must be observed. No write/erase or unverified loader upload. Backup/export semantics (LBA units, user area vs boot areas) must be verified before reading full storage. RT-B remains reference.

## HW-03 loader enumeration — 2026-12-12

- RKDevTool v3.31 screenshot: Found One LOADER Device, Advanced Function available. Windows PnP status OK, class Rockusb Device, VID 2207 / PID 350F. Raw USB serial omitted; not a unique board ID. Physical RT-A assignment relies on operator isolation/label; no CID recheck in Loader yet.
- English UI enabled via config.ini Language Selected=2; help-launch warning observed and dismissed, device enumeration still present. No evidence that this warning affects RockUSB transport.
- Advanced Function offers ReadFlashID, ReadFlashInfo, ReadChipInfo, ReadCapability, current-storage query (truncated button label), ExportImage, Start/Count. No read/export yet. Default Download Image grid contains generic addresses inconsistent with factory partition geometry; do not execute it. Next use read-only queries before selecting export geometry. Backup of boot areas, MaskROM and restoration remain OPEN. No write operation reported.

## HW-02 loader geometry — 2026-12-12

RT-A, RKDevTool 3.31, Loader mode, screenshots supplied by operator. Four query operations report Success.
- Chip Tag 33 35 30 46 (ASCII 350F); Image Chip Flag -RK350F. This is loader chip-family identification, not proof of exact B/G silicon suffix.
- FlashID CS0 45 4D 4D 43 20 (ASCII EMMC plus space).
- FlashInfo: Flash Size 7456MB (7456 MiB given confirmed sector count), Total Sector 0xe90000 = 15269888, LBA Size 1 (raw tool field, not a byte size), Block Size 512KB, Page Size 2KB, ECC Bits 0, Access Time 40, Flash CS 0. Assuming 512-byte logical sectors as observed in factory OS, total = 7818182656 bytes. No inference about physical NAND geometry.
- Capability bytes 15 6F 00 00 00 00 00 00. Enabled: DirectLBA, First4M, NewIDB, SwitchStorage, LBAparity, ReadOTPchip. Disabled: VendorStorage, ReadLBA, ReadComLog, ReadIDBConfig, ReadSecureMode, SwitchUsb3. ExportComLog error consistent with ReadComLog disabled; screenshots sufficient for readout evidence. ExportImage operation remains untested and ReadLBA flag must not be interpreted as proof either of functioning or impossible export.
- Next: query current storage without switching it; on confirmed eMMC try two read-only exports at start 0x0, count 0x80 (128 sectors, expected 65536 bytes), compare SHA256 and GPT signatures. External reference: ArmSoM storage FAQ https://blog.armsom.org/articles/101-rockchip-storage-faq/ describes Loader-mode export and 512-byte sector units; actual RKDevTool 3.31 behavior still needs bench test. No write, erase, loader replacement, or full dump until read path and bounds confirmed.

## HW-02 repeated small export — 2026-12-12

Operator PowerShell transcript reports read-test-01.img and read-test-02.img in RKDevTool Output, each 65536 bytes, both SHA256 6f56dab871a506cbdadf22a108bb28e57256a4862d3eff1af1ecfe2af6451851. Procedure requested Start=0x0, Count=0x80. OP-REPORT PASS for repeatability/length; actual bytes and explicit selected-storage query not supplied. ExportImage works for the small read despite ReadLBA capability flag disabled; that flag alone cannot determine export availability. Verify primary GPT signature, header/entry CRC, partition names/offsets and backup GPT LBA against factory geometry before full export. Full-size export behavior untested; older tools/loaders have reported range limits. Verify full image exact length, first 64 KiB equality, primary and backup GPT CRC and hashes; no destructive test. Keep raw images and storage IDs outside Git.

## HW-02 full-size export — 2026-12-12

Windows file properties screenshot shows SN00-RT-A-emmc-user-original.img, 7818182656 bytes (7456 MiB / 7.28125 GiB), matching factory Linux and Loader geometry exactly. Created 19:10:02, modified 19:15:46 local per screenshot; elapsed file timestamp interval 344 s, not instrumented transfer duration. Length check HW-OBS PASS; content and independent read consistency OPEN. No primary GPT validation output or selected-storage query supplied yet. Next export last 128 sectors (start 0xE8FF80, count 0x80) read-only and compare with full image suffix; compare prefix with both prior small reads, verify both GPT headers and entry CRCs / tables / geometry, calculate full SHA256 and archive outside tool directory. A full-size file is not proof of a restorable backup. No write operation or recovery restore demonstrated.

## HW-02 GPT validation — 2026-12-12

Reviewed RT-A-GPT-validation.txt (lines 1–33) and RT-A-emmc-validation.txt (lines 1–28). Full export length 7818182656 B PASS; both 65536 B prefix reads and independent tail read byte-identical to corresponding image ranges. MBR signature, primary GPT signature, header CRC32, table CRC32 and geometry PASS. Primary header LBA 1, alternate 15269887 (0xe8ffff), usable 34–15269854, entry array LBA 2, 128 x 128 B. uboot 0x2000–0x3fff; boot 0x4000–0x9fff; rootfs 0x10000–0xe8ffde. Backup GPT at last LBA fails signature; backup table CRC not reached. Full-image SHA256 also not reached. No raw image bytes supplied. Do not repair raw backup or flash target. Prior factory UART logs 20261212-164228-RT-A.log and RT-B.log lines 53–54 both report entry-array CRC mismatch followed by backup GPT repair OK; confirmed by rereading. This is relevant prior anomaly, not proof of cause or successful repair. Distinguish invalid source GPT from loader addressing/padding behavior using tail inspection, last-sector export and independent storage read; preserve raw archive/hash even if GPT invalid. UEFI GPT requires alternate header at final LBA (https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html). No downgrade of backup/recovery gate, no new formal acceptance.

## HW-02 0xCC tail diagnostics — 2026-12-12

Reviewed RT-A-GPT-diagnostics.txt (uploaded log SHA256 4eb760b39d75c4b2f795305acd570f165482fe65850282fc50fd37984624eaa7). Last 65536 bytes all 0xCC (line 145); each of 128 sectors CRC32 d3f14c41, expected backup table CRC32 564d56c2, both independently recomputed for all-0xCC buffers of 512/16384 bytes. Primary table CRC32 6e20dcfa, tables differ; no aligned EFI PART signature in last 1 MiB. Full export SHA256 7a4cbf5e4858db4f0a8f03c6867aa498d55d8dc1e6c93d12756287a3c51167d1 (operator log, image bytes not received). Do not treat same-protocol repeat reads as proof of physical contents. Earlier UART GPT warning remains separate.
External reference: https://github.com/xboot/xrock (Tips, RKUSB_READ_LIMIT_ADDR and 0xCC return of requested block count) and https://github.com/rockchip-linux/rkdeveloptool/issues/43 (similar symptom on different SoC/mode). Strong hypothesis of vendor read limit, often LBA 0x10000 / 32 MiB, not yet measured here. No claim that on-media backup GPT is damaged. Next inspect exact start of terminal 0xCC suffix, rootfs superblock, and pinned SDK U-Boot source for RKUSB_READ_LIMIT_ADDR; no SDK modification, no alternate loader upload yet. Retain raw export labeled unqualified. Independent acquisition preferably external Linux/SD or RAM boot with eMMC unmounted and verified identity; factory running Linux tail sample diagnostic only, full live RW rootfs dump not consistent. No repair or write to original.

## HW-02 RockUSB read limit confirmed — 2026-12-12

Operator supplied RT-A-export-limit output and SDK rg output. Actual terminal suffix starts at byte 33554432 / LBA 0x10000; 7424 MiB entirely 0xCC (99.571% of export). RootFS starts at precisely that LBA and superblock magic CC CC rather than 53 EF. SDK u-boot/cmd/rockusb.c:22–38 uses blkstart=start+ums_dev->start_sector; if blkstart+blkcnt > RKUSB_READ_LIMIT_ADDR it fills entire requested buffer with 0xCC and returns blkcnt as success. u-boot/include/rockusb.h:121–123 defines SECTOR_SIZE 0x200 and limit (32 * 2048). This matches the measured boundary exactly. Factory installed U-Boot revision differs from SDK; no direct binary disassembly, but evidence strongly identifies the behavior. Earlier GPT tail FAIL is therefore not evidence of physical backup GPT corruption. No further full exports through this path; preserve hash/diagnostics and mark image invalid as full backup. No SDK patch or target flash. Vendor docs distinguish Lyra Pi A eMMC and Pi B TF storage; external SD boot on this A variant is not established (https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Pi/). Next independent small raw reads from factory Linux with RT-A only, verify actual device/geometry, compare prefix and inspect rootfs/tail. A normal boot can change GPT/rootfs; log this transition and do not claim identical pre-boot state. Offline RAM-based recovery Linux or verified external boot required for consistent full user-area backup; Boot0/1 read separately. No persistent factory provisioning, no repair or flash approved.
