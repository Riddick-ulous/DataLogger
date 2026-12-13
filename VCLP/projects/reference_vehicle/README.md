# Reference Vehicle SIL interface draft

The four reference applications are assigned one exclusive logical User Core
each. Their periods, memory declarations and CAN IDs are initial host
integration parameters. Execution budgets are declarations and still need
analysis and target measurement. This draft does not publish a deployment
manifest or bind these IDs to a physical vehicle.

- `interfaces.json` supplies stable signal UUIDs, owners, units, timing and
  resource declarations.
- The four DBCs describe the matching host interfaces and separate RX from
  TX ownership. The ECU uses the existing Catalog and binding compiler.
- The plant owns the input values and consumes reported results. A future
  FMI plant adapter can provide these signals. Vehicle algorithms, model
  physics and Function Library imports are outside this interface draft.

The host regression compiles the DBCs and the native task bindings using the
same compilers as the existing runtime.
