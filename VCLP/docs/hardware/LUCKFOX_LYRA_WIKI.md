# Luckfox Lyra / RK3506 — VCLP Engineering Knowledge Base

Review: 2026-12-12. Scope: English [Lyra product manual](https://wiki.luckfox.com/Luckfox-Lyra/) and linked product/peripheral/SDK/AMP chapters. Primary engineering references below; auxiliary tutorials indexed rather than copied. Dynamic web documentation, not a pinned SDK revision. This note summarizes the relevant text; image-only connector diagrams, videos, external manuals and downloadable binaries were not independently decoded or qualified in this review.

Evidence levels: **DOC** manufacturer statement; **OBS** SN#00 bench observation ([IBN record](../../hardware/p1/SN00-IBN01-02.md)); **OPEN** unresolved; **VCLP** engineering action/requirement, not a vendor guarantee. No new hardware test, source build, flashing or architectural decision occurred.

## 1. Board selection and applicability (DOC)

Source: [Pi product variants](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Pi/), [Core3506](https://wiki.luckfox.com/Core3506/), [boot support](https://wiki.luckfox.com/Luckfox-Lyra/Getting-Started/overview/).

- Pi A is the non-wireless 8 GB eMMC model, RK3506B, three Cortex-A7 plus Cortex-M0, 512 MB DDR3 class; two 100 Mbps ports (one advertised as PoE), one USB OTG and three hub-connected USB host ports, 23 RM_IO plus five GPIO. Pi A W adds radio; Pi B/B W use TF rather than eMMC. Pi A is documented for eMMC boot and USB flashing, not TF boot.
- SN#00 A/B both match the nominal Pi A configuration by operator report and observed RAM/eMMC/Ethernet. PCB revision and exact silicon marking remain OPEN. The factory DT compatible string alone cannot establish chip suffix.
- Core35060800 and Core35060808 are module variants (without/with 8 GB eMMC), 512 MB external DDR3L, 32 RM_IO, two 10/100 RMII, two USB OTG, 32 × 32 mm, 120 castellations. Vendor temperature range -20 to +60 °C is a module specification, not a VCLP environmental qualification. Module/carrier pinout is distinct from Pi A.
- Pi A is the actual P1 development board, not the final carrier; no board change is implied. Do not copy pin numbers from Lyra Plus/Ultra/Core3506 to Pi.

Other series variants reviewed: [Lyra/Lyra B](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra/), [Plus](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Plus/), [Ultra/W](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/), [Zero W](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Zero-W/). G2/128 MB base/Plus boards, B/512 MB Ultra and Zero W boards differ in storage and Ethernet exposure. Examples are not drop-in board configurations.

## 2. AMP: what the vendor actually demonstrates

Sources: [AMP introduction](https://wiki.luckfox.com/Luckfox-Lyra/Multi-Core-Architecture-Introduction/), [RT-Thread development](https://wiki.luckfox.com/Luckfox-Lyra/RT-Thread/).

| Runtime | Vendor documentation | VCLP disposition |
| --- | --- | --- |
| 2 × A7 Linux + 1 × A7 RT-Thread | Standard mixed AMP example | BSP/boot reference only |
| 3 × A7 Linux + M0 bare metal | Second standard example; M0 bare-metal support | Optional supervisor research, not a requirement |
| 3 × independent A7 RT-Thread, no Linux | Not shown in these Luckfox pages | Required by AR06; OPEN |

The base Lyra without onboard flash/eMMC is excluded by the vendor from the described AMP workflow. Pi A eMMC is in scope. Rpmsg is discussed as an IPC framework, not as evidence of latency, coherency or suitability for VCLP's SPSC contracts.

Specific reference configuration from the RT-Thread article:
- SDK example archive `Luckfox_Lyra_SDK_250815.tar.gz`; manifest example `luckfox_linux6.1_rk3506_release_v1.4_20250620.xml`.
- Board config directory `device/rockchip/rk3506/`; example FIT source `amp_linux_mcu.its`.
- FIT configuration selects `amp2` for RT-Thread or `mcu` for bare metal; example Linux node specifies `cpu = <0xf0 0>`, `load = <0x0090000 0>`, ARM state (`thumb=0`), `hyp=0`, `udelay=0`. Signature example specifies sha256/rsa2048, PSS and key hint dev. These are vendor-example fields, NOT a VCLP memory map, verified CPU encoding or signing policy.
- Custom lunch menu includes `rk3506b_buildroot_emmc_amp_defconfig`, `rk3506b_buildroot_spinand_amp_defconfig`, `rk3506g_buildroot_spinand_amp_defconfig`. The tutorial actually selects a G/SPI-NAND example (Lyra Plus); do NOT copy its numeric selection to SN#00. Choose the B/eMMC candidate by name after source inspection.
- Initial full build and subsequent AMP-only build plus packaging are documented (`./build.sh`, `./build.sh amp`, `./build.sh firmware`). No verified Linux-free build command yet.
- RT-Thread subsystem console: board RX GPIO0_A3, TX GPIO0_A2, 1,500,000 baud; article shows Pi-specific connection figure and an msh prompt. Pin locations/IO-bank voltage and mux conflicts remain to be checked against exact Pi A schematic. This is not automatically the same UART as primary boot debug.

### Required source audit before choosing the first AMP image

VCLP action (WP2.02/2.03): establish actual SDK manifest and per-project commits; find all `*.its` (including possible `amp.its`, `amp_linux.its`, `amp_linux_mcu.its`, `smp.its`); inspect U-Boot AMP loading and CPU-release path, EL/security state, entry/load addresses, DDR reservations, linker maps, RTOS startup/vector tables, per-core GIC routing, cache/MMU and shared memory attributes, clock/reset/DMA ownership, timer and watchdog dependencies. Check whether a three-RTOS configuration exists in the actual archive; if not, derive from verified BSP implementation and separately validate. A mixed reference build is diagnostic only, never acceptance of AR06. No assumed independent per-A7 reset domain or atomic64 support.

## 3. SDK intake and reproducible build (DOC + VCLP actions)

Source: [SDK Image Compilation](https://wiki.luckfox.com/Luckfox-Lyra/SDK-Image-Compilation/), [Cross Compile](https://wiki.luckfox.com/Luckfox-Lyra/Compilation/).

Vendor reference host Ubuntu 22.04 x86_64. WSL2 is a candidate, not qualified by our build yet; wiki FAQ specifically discusses whitespace in WSL PATH. Use a clean Linux-only PATH per build session rather than removing spaces from path names. Keep SDK source/build inside Linux ext4 on the D: WSL virtual disk, not a mounted Windows folder. Verify actual distribution, free physical disk, toolchain and environment. Do not globally redirect /usr/bin/python to Python 2; isolate any verified legacy dependency.

Archive acquisition remains P0. User observed `Luckfox_Lyra_SDK_202610.tar.gz` and matching `.sha256` plus `dl.tar.gz` in official Drive; archive content and checksum not yet obtained. Documentation references an older SDK, so do not equate 202610 with 250815 or the factory image. A Drive-generated outer ZIP is a transport container, not proof of completeness. Inspect members, verify original inner archive against vendor checksum, keep original bytes and record filename/hash/source/date. The cache's actual layout is unverified. No third-party download plugin. Official [download page](https://wiki.luckfox.com/Luckfox-Lyra/Download/) and [hardware docs repository](https://github.com/LuckfoxTECH/Luckfox-Lyra-docs/) are distinct; latter does not establish a full BSP mirror.

Build reference:
| Item | Vendor identifier / purpose |
| --- | --- |
| Source extraction | `.repo/repo/repo sync -l` after archive extraction; local-only sync, not public SDK download |
| Entry point | `build.sh` → `device/rockchip/common/scripts/build.sh` |
| Board config | `device/rockchip/rk3506/`; `luckfox_lyra_pi_buildroot_emmc_defconfig` for non-AMP Pi reference |
| Config selection | `./build.sh lunch`; inspect generated `output/.config` |
| Build/packaging | `./build.sh uboot`, `kernel`, `rootfs`, `firmware` subcommands |
| Output | `rockdev` symlink to `output/firmware`; inspect actual SDK version |
| Images | MiniLoaderAll.bin, parameter.txt, uboot.img, boot.img, rootfs.img, update.img |
| Linux user-space compiler | `prebuilts/gcc/linux-x86/arm/gcc-arm-10.3-2021.07-x86_64-arm-none-linux-gnueabihf/bin`; executable prefix arm-none-linux-gnueabihf- |
| Versions in guide | U-Boot based on 2017.09, Buildroot 2024, Yocto 5.0, kernel 6.1 reference |

The Linux hard-float compiler example does NOT establish the RT-Thread freestanding compiler/ABI. Inspect the RTOS SCons/config/linker flags, FPU context and libraries separately. Pin actual executables by hash/version. Never run vendor build as root. Capture manifest revisions, config, logs, ELF/map artifacts and image hashes, check redistribution/license constraints; do not commit vendor SDK or raw blobs without review. Full reference build first if required by actual scripts, then minimize to repeatable target-only path.

Linux-specific documentation retained for recovery/reference only: [Buildroot Configuration](https://wiki.luckfox.com/Luckfox-Lyra/Buildroot-Configuration/) (`buildroot-config`, rootfs, package cache and single-partition update); [Kernel Configuration](https://wiki.luckfox.com/Luckfox-Lyra/Kernel-Configuration/) (`kernel-config`, kernel/module/rootfs consistency); [Device Tree](https://wiki.luckfox.com/Luckfox-Lyra/Device-Tree/).

## 4. Device tree and board resource discovery

Source: [SDK Device Tree Overview](https://wiki.luckfox.com/Luckfox-Lyra/Device-Tree/), [luckfox-config](https://wiki.luckfox.com/Luckfox-Lyra/luckfox-config/).

| Source (relative to kernel-6.1/arch/arm/boot/dts) | Applicability |
| --- | --- |
| rk3506b-luckfox-lyra-pi.dts | Pi A eMMC |
| rk3506b-luckfox-lyra-pi-sd.dts | Pi B TF |
| rk3506b-luckfox-lyra-pi-w.dts | Pi A W eMMC |
| rk3506b-luckfox-lyra-amp-emmc.dts | Ultra/W, Pi A/A W mixed AMP reference |
| rk3506-luckfox-lyra-ultra.dtsi | common include listed for Pi and B-class variants |

Compare source DTS/DTSI, flattened factory DTS and mixed AMP variant: disabled nodes, reserved memory, clock/reset/IRQ ownership, DMA, GPIO/RMIO and PHY buses. Linux DT is an evidence source, not a prescription for RTOS resource configuration.

Vendor describes `luckfox-config` as dynamic DT/FDT configuration on Buildroot. `/etc/luckfox.cfg` stores boot-reloaded selections; `luckfox-config show` exposes pin locks (candidate read-only query; availability on factory version OPEN). CAN/PWM/UART/I2C/SPI/DSI configurable, some drivers need reboot. Example RMIO assignments are demonstration only, not wiring approval: CAN0 TX/RX RMIO10/11 at 300 MHz controller clock; I2C0 SDA/SCL RMIO3/4 at 400 kHz; SPI0 SCLK/MOSI/MISO/CS RMIO24/25/26/27 at 1 MHz. RMIO flexibility does not remove board routing, electrical or simultaneous-mux constraints. Do not create persistent Buildroot provisioner or change the factory pinmux for its own sake.

## 5. CAN-FD, Ethernet and other peripheral references

Source: [Ultra CAN](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/CAN/), [Plus CAN](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Plus/CAN/). Factory CAN-disabled state is intentional in the vendor examples, consistent with SN#00 DT (OBS). Vendor Linux example uses 1 Mbps arbitration AND data, FD enabled; can-utils and SocketCAN illustrate transport, not 4 Mbps BRS or real-time validation. Some C/Python examples use classic CAN frames. Do not infer native RTOS CAN-FD support or 100% simultaneous load from them. For VCLP verify two controller instances, clock accuracy/bit timing, IRQ/FIFO/DMA, transceiver voltage, isolation/termination, both MACs and four external loaded buses. Keep 500 us RX-completion-to-store contract unchanged.

| Area | Vendor reference / relevance | Limit |
| --- | --- | --- |
| Ethernet | Pi A two 100 Mbps ports (OBS both per node active, light-load ping); Core3506 dual RMII | No RTOS driver, DMA, PHC/PTP or simultaneous budget proof from wiki |
| UART | [Ultra UART](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/UART/) identifies UART0 debug at 1.5 Mbaud | Ultra header numbers not Pi header numbers |
| SPI | [Ultra SPI](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/SPI/) Linux device discovery and loopback example at 1 MHz | Not proof of DMA throughput or SPI CAN suitability |
| I2C | [Ultra I2C](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/I2C/) Linux device discovery / SMBus | Do not blindly scan or force accesses to occupied buses |
| GPIO/ADC/PWM | [GPIO](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/GPIO/), [ADC](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/ADC/), [PWM](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/PWM/) | Linux APIs / examples; no PPS or timer-capture guarantee |
| Audio | [Pi audio](https://wiki.luckfox.com/Luckfox-Lyra-Pi/Audio/) documents ES8311 via I2S/I2C | Does not establish two independent mic channels or RTOS driver |
| LTE | [Pi 4G](https://wiki.luckfox.com/Luckfox-Lyra-Pi/4G/) SIM7600G-H M.2 example, USB serial and NDIS/RNDIS | Not required for RT-node bring-up; no production modem choice |
| Display/radio | [Pi DSI](https://wiki.luckfox.com/Luckfox-Lyra-Pi/DSI/), [Pi WiFi/BT](https://wiki.luckfox.com/Luckfox-Lyra-Pi/WIFI-BT/) | Low priority; Pi A has no built-in W radio |

The key missing vendor information is Linux-free Ethernet/CAN HAL driver behavior, resource ownership, precise timebase, PPS, watchdog/reset and sustained combined-load behavior. Source audit then physical IBN-05–09 tests.

## 6. Boot/debug/recovery and backups

Sources: [Preparation](https://wiki.luckfox.com/Luckfox-Lyra/Getting-Started/overview/), [Image Flashing](https://wiki.luckfox.com/Luckfox-Lyra/Getting-Started/Image-flashing/), [Login](https://wiki.luckfox.com/Luckfox-Lyra/Login/), [luckfox-config](https://wiki.luckfox.com/Luckfox-Lyra/luckfox-config/).

- Factory image is intended for interface testing; vendor updates it infrequently. Our manually observed firmware identity is separate from SDK/image versions.
- Primary debug UART 1.5 Mbaud; confirm exact Pi A connector, ground and IO voltage before wiring. Begin passive board-TX → adapter-RX plus GND, no power/adapter TX. Verify adapter supports actual baud rate and level. Capture from cold power-on through bootloader and kernel/RTOS. Subsystem UART separately documented in AMP article.
- Loader mode is vendor-preferred for regular upgrade. BOOT held during USB connection, or RESET held then BOOT held and RESET released, is the documented entry sequence. Verify correct single physical board and RKDevTool enumeration before any operation.
- Forced MaskROM is fallback if Loader unavailable. Vendor shows model-specific short-to-GND method. Exact Pi A test point is image-only in the preparation guide; no pin is assigned here. Inspect actual board and schematic first; no guessed shorts.
- Vendor tool reference: Windows RK Driver Assistant + RKDevTool (linked archive RKDevTool_Release_v3.31.zip); Linux x86_64 upgrade_tool v2.17 or SDK rkflash.sh. Direct binary links were found but download/execution/checksums not verified. Windows tools preferred for this bench; WSL USB passthrough not needed for compiling. SDK docs describe update.img whole image and partition-specific updates; do not execute flashing yet. No supported Ethernet-only recovery proof.
- Important distinction: luckfox-config Backup Rootfs on Pi A creates an ext4 filesystem image from mmcblk0p3, not complete eMMC raw storage. For VCLP need offline-consistent user-area backup including gaps and GPT, separately accessible boot0/boot1 and relevant configuration/partition metadata; RPMB handling must respect authentication and device semantics. A live dd of a mounted writable rootfs is not a guaranteed consistent golden image. Verify bytes, hashes and recovery method before any flash. RT-B remains factory reference, RT-A only first development target.

Official direct tool links (not locally downloaded):
- [RKDevTool v3.31](https://files.luckfox.com/wiki/Omni3576/TOOLS/RKDevTool_Release_v3.31.zip)
- [upgrade_tool v2.17](https://wiki.luckfox.com/assets/files/upgrade_tool_v2.17-bfd48dcdba9fd8013872ca2abff19a8d.zip)
- Driver Assistant linked in Preparation; use vendor source.

## 7. Review coverage / navigation for auxiliary pages

All top-level manual categories were traversed. Relevant technical text extracted above; the following branches were screened/indexed at lower priority, not audited line-by-line. Links are retrieval pointers, not cached copies.

| Branch | Sources | Decision |
| --- | --- | --- |
| Product introduction | [Index](https://wiki.luckfox.com/Luckfox-Lyra/Introduction/) and six model pages in §1 | Variant distinctions retained |
| Install / login | [Install](https://wiki.luckfox.com/Luckfox-Lyra/Getting-Started/), [Login](https://wiki.luckfox.com/Luckfox-Lyra/Login/) | Recovery/debug retained; never disable host firewall globally as login tutorial suggests |
| Basic usage | [File Transfer](https://wiki.luckfox.com/Luckfox-Lyra/File-Transfer/), [Linux Basics](https://wiki.luckfox.com/Luckfox-Lyra/Linux-base/), [Cross Compile](https://wiki.luckfox.com/Luckfox-Lyra/Compilation/), [Text Editor](https://wiki.luckfox.com/Luckfox-Lyra/Text-Editor/), [System Configuration](https://wiki.luckfox.com/Luckfox-Lyra/Autostart/) | ADB/SCP, shell/startup reference; do not develop disposable persistent Linux config |
| Peripherals | [Pinout](https://wiki.luckfox.com/Luckfox-Lyra/Pinout/), [Pi](https://wiki.luckfox.com/Luckfox-Lyra-Pi/), [Zero W](https://wiki.luckfox.com/Luckfox-Lyra-Zero-W/), [Plus GPIO](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Plus/GPIO/), [Ultra GPIO](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Ultra/GPIO/) | Plus and Ultra GPIO/ADC/I2C/SPI/UART/PWM/CAN/DSI/I2S and Ultra radio branches opened; Pi and Zero W display/radio branches opened; lower relevance example code not imported |
| SDK | [SDK index](https://wiki.luckfox.com/Luckfox-Lyra/SDK/) | All four guide topics reviewed |
| AMP | [AMP index](https://wiki.luckfox.com/Luckfox-Lyra/Multi-Core-Architecture/) | Both articles reviewed, major gap triple RTOS |
| GUI | [Qt](https://wiki.luckfox.com/Luckfox-Lyra/GUI/QT/) | Outside RT-node target scope |
| FAQ | [FAQ](https://wiki.luckfox.com/Luckfox-Lyra/FAQ/) | Linux reserved/CMA memory explains discrepancy; SPI NAND example not our eMMC layout; test points for other model not transferable |
| Download | [Download](https://wiki.luckfox.com/Luckfox-Lyra/Download/) | Datasheets, schematics, Core3506 XLS, official archive and support references; see [pinned local sources](QUELLEN.md) |

## 8. Immediate priorities / acceptance boundaries

P0: obtain authentic SDK archive, checksum and usable manifest; establish exact toolchain/BSP source map and Linux-free AMP feasibility. Record archive identity and version differences (factory build vs guide vs current download). Then source review and build. In parallel only necessary prerequisites: passive UART, backup, recovery mode discovery. Flash authorization remains gated by verified target, backup, matching image, recovery procedure and board identification.

WP2.01/2.02 remain partial; WP2.03/2.04 target tests still open. No architecture edits or new host-side production features. Reusable result: source map and risk checklist; not a new BSP, pin assignment, deployment tool or hardware qualification.
