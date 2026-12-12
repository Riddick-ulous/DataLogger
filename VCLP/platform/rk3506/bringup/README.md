# P1 factory commissioning — SN#00

WP2.01 / WP2.02 preparation, IBN-01 and IBN-02.
[Physical evidence and open tests](../../../hardware/p1/SN00-IBN01-02.md).
This is a commissioning tool for the vendor Buildroot image, not target
firmware or a product acceptance test.

## Naming and physical labeling

| Role | Assembly | Label | Runtime USB/ADB name | ETH0 direct | ETH1 bulk |
| --- | --- | --- | --- | --- | --- |
| RT-A | SN#00 | SN00-RT-A | VCLPRTA00 | 10.77.0.1/30 | 10.77.1.11/24 |
| RT-B | SN#00 | SN00-RT-B | VCLPRTB00 | 10.77.0.2/30 | 10.77.1.12/24 |
| ENG-PC | external | — | — | — | 10.77.1.100/24 |

The names and IPs are P1 commissioning assignments, not new frozen ICD
allocations. Physically label boards before first enrollment. The local
registry binds role to the SHA-256 of the eMMC CID readout; it does not
replace a future provisioned device ID. Replacing an eMMC/board requires
explicit operator review and re-enrollment; never auto-overwrite a mismatch.

## Prerequisites and wiring

- Windows, Python 3.9+, Android platform-tools ADB (manual run: 37.0.3),
  Windows OpenSSH client, isolated unmanaged switch, two suitable USB data
  ports/cables and three bulk Ethernet cables plus one direct Ethernet cable.
- Use only the board's documented USB-C supply. No GPIO power, PoE, CAN
  transceivers or vehicle connections. Use separate adequately rated ports.
- Disconnect other ADB devices, including phones and network ADB sessions.
  On first entry connect only A by USB and ETH1 to the isolated switch.
  B must not yet be attached by USB. If B was running, shut its OS down
  cleanly before removing its power; disconnect B ETH0 until the direct-link stage.
- Keep the ENG-PC's isolated physical Ethernet adapter connected to the switch.
  No Internet connection sharing, bridge, routing or DHCP on this bench.
  USB RNDIS interfaces are not used; duplicate factory USB IPs are possible.
  Do not point the script at WLAN, VPN, or home-network adapters.
- A and B have duplicate factory USB/CPU serials. A remains powered and
  attached after it is renamed, then connect B. Never power-cycle A midway:
  the temporary identity would be lost and the duplicate serial could recur.

Topology at final test: PC ↔ switch ↔ ETH1 of both RT nodes; ETH0 A ↔ ETH0 B
directly. Both USB cables remain attached for this factory-only procedure.

## Run

From the repository root in PowerShell (administrator only if setting PC IP):

```powershell
Get-NetAdapter -Physical | Format-Table Name,InterfaceIndex,Status
py -3 VCLP/platform/rk3506/bringup/ibn_factory.py --self-test
py -3 VCLP/platform/rk3506/bringup/ibn_factory.py --interface-index 9
```

Replace 9 with the actual isolated physical adapter index. The last command
expects 10.77.1.100/24 already assigned to that adapter. If absent, add
`--configure-pc` from an elevated shell; it checks for conflicting IPv4
routes/default gateway and asks before setting the temporary address
(netsh store=active, no gateway). Operator must ensure physical isolation.
Use `--adb <path>` if ADB is installed elsewhere; `--output <absolute-path>`
to choose a local evidence directory outside Git.

1. At the A prompt verify the physical label, connect A, wait for boot and
   type A. The runner polls ADB for up to 120 s after confirmation and requires exactly one visible ADB
   target, reads its eMMC CID hash, checks ETH1 carrier and asks for initial
   enrollment. It captures the vendor baseline and assigns ETH1.
2. Authenticate to A via SSH interactively. Normal SSH host-key verification
   applies; no passwords or keys are stored by the script. It verifies
   the CID again over SSH before using the observed rockchip ConfigFS gadget
   path and UDC to rename A. It rechecks the new ADB name and CID.
3. Keep A attached; at the B prompt connect B USB and ETH1. The runner
   waits up to 120 s for A plus exactly one new device and requires a different CID. Repeat the
   same process for B. Runtime name becomes VCLPRTB00.
4. At TEST prompt connect ETH0 directly. Both bulk links stay on the switch.
   The runner assigns ETH0, checks four links at 100 Mbit/s full duplex,
   node routes/no default gateway, two PC TCP/22 connections, two PC pings
   (4 replies each), and four interface-bound peer pings (10 replies each).
5. Inspect result.json and SHA256.json in the printed run folder. PASS only
   means these functional factory-Linux checks passed.

For repeated checks in the same boot session, with both already enrolled
and named:

```powershell
py -3 VCLP/platform/rk3506/bringup/ibn_factory.py --interface-index 9 --test-only
```

Default local output: C:/VCLP-Hardware/SN00/identity.json plus unique UTC
run directories. Captures contain raw identifiers, network details and
kernel logs. Keep these out of Git; commit sanitized summaries only.
The runner hashes captured bytes and the script, not its own hash manifest.

## Failure / restart

The staged ADB wait polls approximately once per second; a missing or temporarily offline device is not immediately a failure. Extra ready devices or an ambiguous identity still abort; the CID checks remain mandatory before any target writes. A timeout is recorded in the run report.

Fail closed on ambiguous ADB identity, wrong CID, missing link, unexpected
gadget configuration, conflicting routes, SSH failure or missing replies.
No automatic flash or recovery. A stopped run may leave partial runtime
configuration and the enrolled identity registry; it does not roll back.
Inspect the printed failure and local result. For a fresh staged run,
disconnect B safely and repeat with A only; preserve the registry. After a
cold start, assume factory USB names and network settings are restored: the
runner changes only live ConfigFS and IP state, not boot-time files. Local
identity.json and evidence survive. Repeat staged commissioning; test-only
is intended for an already configured boot session. PC IP set with
store=active may also need reconfiguration after a PC restart.

The vendor service can rebind the USB gadget automatically. Manual remedy
on the intended node, **over its verified Ethernet SSH session only**:
read /sys/kernel/config/usb_gadget/rockchip/UDC and the
strings/0x409/serialnumber attribute, verify expected UDC ff740000.usb,
unbind, change serial, and rebind if still unbound. The runner performs
this sequence and verifies both values; if it fails, stop and investigate.
Do not blindly trust an SSH host-key change, disable host-key verification,
or run unspecific adb shell with both boards attached.

## Verification and roadmap

Initial host checks were reported for the original runner. The first Windows bench attempt reached the B stage but aborted because B was not yet visible in ADB. The revised 120-second-wait runner completed a full physical Windows run
on SN#00 (operator-reported PASS, 2026-12-12 UTC run
20261212T135921-369080Z, branch baseline 8f87a0f). Raw run artifacts remain
local and have not yet been independently reviewed. A subsequent progress-only
revision prints capture stages, periodic enumeration status, 14 numbered
functional checks with durations and peer RTT summaries, and report status.
The progress revision and revised host self-tests remain to be executed.
No cold-start persistence test was performed.

Next IBN-03: pin SDK/RT-Thread/BSP and toolchain, establish UART, secure
original eMMC backup including boot areas, prove MaskROM/recovery and
reproducible image build before changing any flash. Only one physical
board connected for initial destructive tests. RT-B remains the reference.

Future Linux-node commissioning should reuse role enrollment, manifests,
artifact hashes, checks and results with a target transport abstraction:
discovery, authenticated target description, staged transfer, integrity
verification, controlled activation/restart and previous-good recovery.
A normal deployment over ETH1 is distinct from recovery of an unbootable
node. Ethernet-only initial flash/recovery is not demonstrated and needs
an actual bootstrap/loader and hardware recovery path; retain physical
recovery access. Neither Windows nor ADB may become a runtime dependency
of the RT nodes. No changes to released AR/IR/ICD contracts.
