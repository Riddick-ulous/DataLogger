# BUILD-011C independent SDK artifact review — 2026-12-17

Reviewed actual operator archive and standalone amp.img, not only console
summaries. ZIP 1676760 bytes SHA256
83158d119d140dc226e0016ac631b57cd227994d9d9289edfce02afb5a0e77e5.
All 41 entries CRC verified, six candidate SHA256 entries match. Standalone
amp.img byte-identical to archive member. Original 209174-byte SHA256
11116480c8d620dc2efda2c1652a9fa6cfa17274586feb100cfc7b9eabf823e0.
Pinned local FIT parser and canonicalizer independently reproduce 208206-byte
FIT SHA256 90c3b8f2c9803fe649776403c9df647da47d20540766dfac03baeedb2abc5fe8.
All three extracted FIT payloads byte-identical to archived core binaries.
Generated main SHA256 d0302a0a3fdadd459cac1118a9cd0978e864498b7aea3af9f343514eeea704e2;
exact pinned CAN fragment occurs once. ELF audit text shows intended three
load regions; ELF binaries themselves are not present for independent audit.

## Warning review
main.can.c:1154 contains two independent if statements on one line in the
legacy CAN regression loop. No changed control flow implied. Line 2818
closes vclp_native_main (int): final unconditional for (;;) contains no
break or return; valid management handoff enters another infinite loop
earlier. Missing-return warning is not an observed reachable fall-through.
Clean up both in a later source revision; do not silently change the
reviewed image. Full SCons logs put bare "error:" after "git ret 1", during
SDK version discovery, not the compiler or link. All three builds completed.
Warning counts 6/12/12, vendor unused-code warnings not waived for release.

## Bench restrictions
Valid handoff uses mg_run, starts passive acquisition with explicit silent
and work mode register readback. Invalid handoff still enters the inherited
active local diagnostic suite (main.can.c:2788-2794). Therefore the entire
image is NOT unconditionally passive. First activation must have CAN cables
disconnected, isolated Ethernet, UART capture and no vehicle connection.
Only attach isolated CAN stimulus after verified source=1, correct FIT and
fresh transaction, management health and op5 live_mask=3. Management
health alone does not establish CAN acquisition success. An active external
ACK participant is needed for normal CAN traffic because the DUT is silent.
No U-Boot/flash artifact from the archive may be deployed in this test.

## Executed independent tests
review_011c_artifact.py executed on actual uploaded image/archive with pinned
legacy tools and fragment. PASS actual archive; five negative cases rejected:
wrong expected hash, modified standalone image, modified CAN fragment,
modified archived core, modified generated source. 6/6 offline checks.
No target access, TFTP or reboot. No rebuild or full CI run in this review.
Archive self-hashes are consistency evidence, not cryptographic source-to-
binary attestation; a second reproducible SDK build remains separate.

Artifact review gate PASS for isolated RAM bench consideration only.
Operator activation approval still required. Existing authenticated
Engineering composition/admission remains open. No project COMMITTED,
CAN timing/throughput or target runtime qualification claim.
