# Reference Vehicle SIL interface draft

The four reference applications are assigned one exclusive logical User Core
each. Their periods, memory declarations and CAN IDs are initial host
integration parameters. Execution budgets are declarations and still need
analysis and target measurement. The host deployment manifest identifies
the prelinked SIL owner and its local artifacts.

- `interfaces.json` supplies stable signal UUIDs, owners, units, timing and
  resource declarations.
- The four DBCs describe the matching host interfaces and separate RX from
  TX ownership. The ECU uses the existing Catalog and binding compiler.
- The plant owns the input values and consumes reported results. A future
  FMI plant adapter can provide these signals. Vehicle algorithms, model
  physics and Function Library imports are outside this interface draft.

The host regression compiles the DBCs and the native task bindings using the
same compilers as the existing runtime.

## Run the four native applications

From `VCLP/`, use the pinned host build and MDF packages documented in
[CI](../../ci/README.md).

```sh
cmake --build build/host --target vclp_reference_vehicle
run=$(mktemp -d)
python -m simulation.virtual_ecu.reference_sil --build build/host \
    --root "$run" --seed 42 --multicast > "$run/trace.json"
python -m unittest discover -s tests/sil -v
```

The runner writes the recording to `$run/run`, transfers the stopped session
through the existing service and SysInspect download client to `$run/download`,
and prints the trace, admission report and independent historical analysis.
`--multicast` activates the existing relay and receiver over loopback, with an
incarnation and profile for each native node. The same seed yields the same
logical result with the in-process telemetry feed or multicast enabled.

| App | Logical node / core | Period | Peer dependency |
| --- | --- | --- | --- |
| Dynamics | RT-A / 0 | 10 ms | — |
| Traction | RT-A / 1 | 5 ms | Thermal |
| Thermal | RT-B / 2 | 100 ms | — |
| Energy | RT-B / 3 | 50 ms | Dynamics |

The fixture loads four independent C descriptors and uses two native Stores
under one serialized host coordinator. Each App reads a native snapshot and
uses its own lifecycle, output ring, parameter bank and four-entry TX port.
Native C invokes the existing SDK `can_send` API. The simulator accepts the
copied ICD-05 request bytes and reports send and receive separately. It also
limits each logical bus to four outstanding transfers. Sensor inputs are a
scripted acceleration/braking sequence, temperature ramp and voltage decline.
The C calculations are simple integration probes. A reviewed Function Library
and an optional FMI plant can replace the respective probes and input source.

At seed 42, the 450 ms scenario produced 151 committed publications and 80
application-originated simulated CAN FD sends, independently reconstructed by
request ID, bus, timestamp and payload. The controller rejected eight Traction
requests while bus-off. A Dynamics release at 190 ms reached the injected
deadline boundary after CAN submission. Its staged publication was discarded
and the accepted request still completed. Thermal rejected its invalid sensor
input, Traction reported invalid peer-dependent output during the interruption,
and both recovered on fresh inputs. Original and effective native inputs
remain separately readable in MDF during simultaneous stimulation.

The recorder reported zero dropped windows or observations. It closed after
15 committed MDF segments, 434,144 bytes in this host run. The triggered
recording is explicitly incomplete because this short scenario ends inside the
requested 60-second post-window. The declared CPU budget is 100,000 ppm per
logical core. Physical timing, target memory and ISO CAN behavior are unqualified.

## Reproduce the connected REG-14 host profile

Use the existing host and MDF dependency pins. The temporary root needs free
space for the admitted 128 MiB retention profile, its 2 MiB artifact budget
and 18 MiB manifest headroom.

```sh
cmake --build build/host --target vclp_reference_vehicle
run=$(mktemp -d)
python -m simulation.virtual_ecu.reference_sil --build build/host \
    --root "$run" --seed 42 --full-window --network --multicast > "$run/trace.json"
VCLP_REFERENCE_BUILD=build/host python -m unittest discover -s tests/sil \
    -p test_four_app_reference.py -v
```

The driver hosts the existing experimental Engineering service on IPv4
loopback. An operator stages the package, disconnects after the first chunk,
resumes and verifies native startup. Two clients connect with independent
credentials and read the four Catalog-bound outputs. The operator starts the
Python recorder, applies a scalar edit and stops the session. A reader
disconnects during a transfer and resumes verified download while native
execution and segment publication continue.

| Output | Location |
|---|---|
| Current owner state, staged content and verified manifest archive | `$run/deployment` |
| Recording and calibration artifacts | `$run/recordings/run` |
| Downloaded checkpoint at 61 seconds, explicitly incomplete | `$run/active-download` |
| Final verified session for SysInspect | `$run/download` |
| Package hashes, native commit counts, loss and replay statistics | `$run/trace.json` |

The trigger is at logical 60 seconds. The driver records each of four native
outputs at 1 Hz with a complete pre/post window. Raw capture includes the
initial fault scenario and the first 10 ms of each subsequent logical second.
All four apps continue executing their own periods. The test driver waits for
the storage boundary before advancing logical time. Host measurements from
this profile do not qualify sustained real-time I/O or physical CAN timing.
