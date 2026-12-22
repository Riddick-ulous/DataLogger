# BUILD-011C-01 — RAM firmware transport seed

Candidate for integration into the existing physical RK3506 deployment path.
No device access was performed. No GitHub commit was created. No production
or physical qualification is claimed.

## Contents and use

- `vclp_rk3506_link.py`: replacement candidate for the existing bench Link.
- `vclp_rk3506_transport.py`: RAM transport adapter with externally supplied UUID,
  persisted per-transaction receipt, single reboot commit and read-only recovery.
- `test_rk3506_transport.py`: executable standard-library tests.
- `test-results.txt`, `SHA256SUMS.txt`: local verification evidence.

Place the three Python files in a **copy** of the existing Tools directory,
not the active bench tooling. Retain the original link and existing pinned
management/boot helpers. From that copy, execute:

```powershell
py -3 -m unittest -v test_rk3506_transport
py -3 vclp_rk3506_link.py --help
```

These commands do not connect to a real target. All management and TFTP I/O
in the transaction tests is simulated; two local subprocess tests exercise
the helper lifecycle without network access. The actual original FIT parser,
canonicalizer, envelope and unpack functions and management health predicate
are exercised. Test FIT payloads are synthetic and not bootable firmware.

## Unchanged dependencies used in verification

The original Tools.zip supplied the following files, whose hashes were checked
against the existing pinned source chain. They are NOT replaced by this package.

```
f0e976cc8d7b7dbf0ac153ae34f9e02ab21b6409ef30aa30dc036ec5696ea266  vclp_r02b.py
efb8b8bf3672c9b8553f6fbf688b935c469db6084904c65062965e8cb5974b2f  vclp_011a_r02a_stage_fix.py
e157b308d337b2ab2f44319cfddfd52025417f434fd304db165420ae498012c5  vclp_build011a_r02a.py
292d4a84c5246d53b2cb3841016f75f355739f302ec8f8c1f3e779290e5b9246  vclp_build011a_boot_audit.py
```

## Integration boundary

The upstream authorized single control owner must generate and persist its
transaction UUID and the immutable receipt location before calling
`Link.activate_ram(..., transaction=UUID(...), receipt=...)`. The receipt
records the actual target role/CID binding, raw component and canonical FIT
hashes, prior boot identity, and uncertainty before issuing the one reboot
commit. Reconciliation reads status only. The same receipt must be used after
restart; never bypass an uncertain transaction with a fresh UUID or path.
`PREPARED` without a commit is not automatically replayed either. This seed
assumes the existing coordinator fences simultaneous operations; it is not a
multi-process lock, a trust provider, or a full deployment journal.

`VERIFIED_RAM_RUNNING` is narrower than ICD-09 COMMITTED. No native project
activation, target generation admission or previous-good rollback is implied.
A lost TFTP completion log is distinguished from independently verified fresh
runtime readback. The original CLI remains unmodified; the revised Link adds
required transaction/receipt arguments for its activation interface and
`reconcile-ram`. Its IN_DOUBT CLI status exits with code 2.

Windows file flush + atomic replacement is a development-only profile;
POSIX directory fsync remains in place. Windows and crash/power-loss durability
are not qualified. The simulated restart test reconstructs the adapter and
reopens the persisted receipt after injected interruption; it does not kill a
real Windows service. Full repo regression and actual UDP/TFTP/FIT boot,
physical readback and ARM integration remain NOT_RUN. Do not execute a real
activation until the owner integration is reviewed and the operator explicitly
authorizes the isolated bench test.

## Next increment

Integrate this candidate with existing LocalDeployment (011C-02). Map owner
incarnation separately from the expected RT reboot, bind the coordinator's
pending record to the transport receipt and actual artifact/target identity,
and exercise timeout/reconciliation end to end. Preserve Linux persistence
semantics and the existing admission/authorization contract. Do not invent
project generation or boot evidence. Keep RT-B unchanged.
