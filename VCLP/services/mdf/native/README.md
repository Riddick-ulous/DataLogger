# Experimental R05 host shadow recorder

The Python recorder remains the default. This executable consumes a bounded
offline replay of actual native Capture commits. It has no production backend
selector and is not run by the normal recorder.

Use a Linux checkout of mdflib at
`2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16` (v2.3.0). The script checks
the revision and tracked source cleanliness. Build the host fixtures and run
the MDF test environment with its pinned Python dependencies.

```sh
python ci/run_host.py
sh services/mdf/native/build_shadow.sh "$MDFLIB_SOURCE" "$MDFLIB_BUILD" /tmp/vclp-r05-shadow
python ci/check_r05_storage_fault.py /tmp/vclp-r05-shadow
python ci/run_r05_shadow.py /tmp/vclp-r05-shadow /tmp/vclp-r05-result --hz 100 --seconds 1
```

The test admits two fixed native tasks with 512 UInt32 channels each. It
creates one MDF file per task and rejects inputs outside the admitted subset.
The 60-byte shared row carries standard MDF time, exact integer times,
publication identity, loss count and revision reference. Each channel uses
four value bytes, one quality byte and one local-state byte. The sidecar
binds constant source context for the segment. This replay only admits the
initial context, valid samples, contiguous commits and no parameter revision.
The comparison reads every channel and compares against the Python recorder.

mdflib creates standard channel and block definitions and finalizes the
file. The stock per-sample API uses its worker queue, so this adapter uses
pinned private library interfaces for a plain uncompressed DT block. It
does not start that worker. The adapter borrows one block at a time through
the synchronous storage call. It uses no upstream source patch. The
existing segment commit helper verifies the artifact and publishes the
manifest. A failed write leaves a pending artifact for inspection.

Live Capture admission, independent asynchronous recorder consumers,
Profiles B and C, nontrivial calibration provenance, native CAN and target
qualification are open.
