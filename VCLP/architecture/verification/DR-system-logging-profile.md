# Decision request — mandatory SystemLoggingProfile (open)

Affected: GA-001 / ICD-08, ICD-11, AR45/48, WP1.13, WP3.03,
WP3.04 MDF-001/002 and G5. The approved text requires a versioned mandatory
profile in addition to the user budget. It names categories and logger-status
fields, but leaves exact Catalog identities, types, rates and event schemas
open. The current MDF host list is provisional and is not a production profile.

| Alternative | Trade-off |
| --- | --- |
| Approve a minimal version 1 profile with explicit IDs, types, producers, rates and events | Enables implementation and capacity tests soon; requires a later additive revision for extended diagnostics. |
| Approve a comprehensive profile from all GA-001 and ICD-11 health fields | Maximizes early observability; raises storage, CPU and schema-review burden. |
| Keep profile deployment-specific but require a fixed mandatory category schema | Flexible rates and hardware variants; makes cross-device acceptance and capacity comparison harder. |

Recommendation: approve a minimal version 1 profile and explicit event schema,
with additional health fields in a separately versioned extension. For every
item specify stable UUID, type/unit, owning producer, sample/event rate,
source timestamp/domain, invalid/stale rules, priority and retention. Decide
whether the ten provisional host names correspond to that version; none is
promoted here.
