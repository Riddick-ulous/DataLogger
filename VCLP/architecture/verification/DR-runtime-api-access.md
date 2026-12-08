# Decision request — native app API access (open)

Affected: ICD-02 / AR21–23, WP1.05 ABI-003 and WP1.06, WP1.07, WP5.03.
The approved header declares opaque `vclp_ctx_t` and `vclp_api_v1_t`, but
does not define how an independently compiled app hook obtains the API table.
The current C reference app defines its own private context and does not use
`read` or `publish`. The host lifecycle and scheduler can execute hooks, but
a native app cannot use the approved API without an additional contract.

| Alternative | Trade-off |
| --- | --- |
| Add a versioned `vclp_get_api_v1(ctx)` accessor | Preserves current hook/descriptor layout; adds a symbol and requires version, lifetime and capability rules. |
| Pass the API table as a second hook argument | Direct and explicit; breaks the current hook ABI and C/Rust bindings. |
| Put a defined API pointer in the context layout | No extra lookup; exposes context layout and requires cross-target alignment/version rules. |

Recommendation: a versioned accessor with size/major/minor validation and a
task-lifetime API view. Confirm whether app hooks may use it during each
lifecycle phase and how producer/consumer capabilities bind to handles.
Until approved, no production ABI symbol or context layout is added.

Separate unresolved publication contract: ICD-02 says `publish()` stages
outputs until task end, while the current Signal Store publishes immediately.
A host adapter must specify ownership, snapshot generation, atomic end-of-task
visibility and failure handling before it can connect native apps to Store.
