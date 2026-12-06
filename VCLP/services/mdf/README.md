# WP3.04 — host library interoperability probe

This is a bounded MDF 4.2 candidate evaluation, **not** the VCLP writer.
`poc.py` writes two rate groups, explicit quality channels and integer source
nanoseconds using asammdf 8.8.35 (LGPL-3.0-or-later). The test opens the
result with the independent mdfreader 4.8.1 (GPL-3.0-or-later) and checks
values, quality and timestamps. mdfreader is test-only and no library code is
vendored. Transitive versions are pinned in `ci/mdf-poc-requirements.txt`.

From VCLP, after installing that requirements file into an isolated venv:

```sh
python -m unittest discover -s tests/mdf -p 'test_*.py'
```

Open: 32,768-channel and 2,048,000 sample/s 60-second profiles, CPU/RAM/disk
measurements, Raw CAN layout, event/checkpoint history, recovery, concurrent
read, bounded capture queue and production writer selection. No MDF-001–004
acceptance claim follows from this small probe.
