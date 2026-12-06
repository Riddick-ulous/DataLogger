# Host channel catalog prototype

`Catalog` validates descriptors, orders them by canonical UUID, and exports
deterministic UTF-8 JSON with a SHA-256 digest. The local deployment
generation is excluded from that digest. The owning deployment increments
the generation on replacement. Handles belong to that deployment and
expire when its generation changes. Slot 65535 is a valid slot.

Source keys produced by `dbc_source_key` include bus, IDE, CAN ID, message,
signal and mux. The importer supplies qualified display names and stable
UUIDs. `merge` deduplicates matching declarations and rejects conflicts.
This scope starts after DBC/code extraction. JSON is a prototype for
metadata and finite JSON defaults. Byte and nonfinite defaults require an
interchange encoding decision. Run the tests from VCLP with
`python -m unittest discover -s tests/catalog`.
