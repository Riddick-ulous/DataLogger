# Recording research harnesses

These tools are outside the deployed build and recording runtime. Read the
[R01–R04 report](../../architecture/verification/recording-research/report.md)
for scope, data, safety boundaries and the approval gate for any migration.

Run from `VCLP/`. Use the host Python environment with the pinned MDF
dependencies from the existing reference runner. Paths are examples and
output directories must be fresh. The 60-second baseline directory is
produced by the previous paced native-to-MDF fixture.

```sh
python research/recording/audit_mdf4.py /tmp/vclp-sustain-60s --out /tmp/blocks.json
python research/recording/reference_matrix.py /tmp/r01-reference
python research/recording/schema_budget.py > /tmp/record-budgets.json
python -m cProfile -o /tmp/reference.prof ci/run_native_fanout_mdf.py --group-channels 16 --out /tmp/reference-profile
```

mdflib source is fetched independently. No upstream or build binaries are
committed. The harness uses the exact tag and checks the commit before build.

```sh
git clone --depth 1 --branch v2.3.0 https://github.com/ihedvall/mdflib.git /tmp/mdflib-r03
sh research/recording/build_native.sh /tmp/mdflib-r03 /tmp/mdflib-r03-build /tmp/r03-native
python research/recording/bench_native.py /tmp/r03-native screen /tmp/native-screen.json
python research/recording/bench_native.py /tmp/r03-native fast /tmp/native-fast.json
python research/recording/bench_native.py /tmp/r03-native sustained /tmp/native-sustained.json
python research/recording/compare_compact.py /tmp/r03-native > /tmp/compact-comparison.json
python research/recording/bench_native.py /tmp/r03-native pool /tmp/native-pool.json
python research/recording/bench_native.py /tmp/r03-native fastpool /tmp/native-pool-fast.json
python research/recording/crash_native.py /tmp/r03-native > /tmp/native-crash.json
/tmp/r03-native --can /tmp/native-can.mf4
```

For the isolated Rust reader/writer comparison, use Rust 1.90.0.
The combined local experimental binary links GPL-3.0 code. Keep it local
unless redistributing under an independently reviewed compatible license.

```sh
git clone https://github.com/ratal/mdfr.git /tmp/mdfr-r03
git -C /tmp/mdfr-r03 checkout --detach 138404734b27ebbf01a1b4ae2a978a7277bb6cf9
CARGO_TARGET_DIR=/tmp/mdfr-target cargo +1.90.0 build --manifest-path /tmp/mdfr-r03/Cargo.toml --locked --release -p mdfr-core --no-default-features --features std
rustc +1.90.0 --edition 2024 -O -L dependency=/tmp/mdfr-target/release/deps --extern mdfr_core=/tmp/mdfr-target/release/libmdfr_core.rlib research/recording/mdfr_smoke.rs -o /tmp/r03-rust
/tmp/r03-rust /tmp/native-rust.mf4
python research/recording/check_interop.py /tmp/native-can.mf4 /tmp/native-rust.mf4
```

The benchmark modes keep one data file at a time in a temporary directory
and delete it after independent readback. Durations labeled `logical`
vary only the count of samples in a file. The raw sink prototype polls on
the consumer thread. There is no deployed native IPC protocol or runtime
activation step here.

> Classification: **REFERENCE**. This directory preserves R05 experiments and
> historical research evidence. Product Capture and MDF responsibilities are
> owned by `services/capture/` and `services/mdf/`; do not derive new product
> limits or requirements from these benchmark helpers. See
> `architecture/component-classification.md`.
