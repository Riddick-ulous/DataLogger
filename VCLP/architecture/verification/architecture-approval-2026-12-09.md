# Approved architecture supplement · 2026-12-09

Approval baseline: 5e408075a3cbebc46f0947f088498e7c67dc7557.

| Decision | Controlling approval | Trace |
| --- | --- | --- |
| [A](DR-runtime-api-access.md) | Add SDK v1.1 scoped accessor, preserve opaque context and binary layouts | ICD-01/02/03/09, AR21–25, WP1.03/05/06, WP2.09/10/11, WP5.03 |
| [B](DR-task-publication.md) | Per-core SPSC batch publication. 256 inputs, 64 outputs and 256 attempts are the standard profile. Larger static profiles require measured resource and timing admission. | ICD-01/02/03/07/08/09/14, AR05/06/07/23/26/39, WP1.04/07, WP2.05/09, WP3.02/04/08/11 |
| [C](DR-system-logging-profile.md) | Core V1 plus independently admitted optional profiles and higher diagnostic rates. Event and storage budgets are provisional pending measurement. | ICD-01/08/11/14, GA-001, AR45/48, IR05, WP1.13, WP3.02–05 |

Local batch commit and receiver visibility are distinct. Cross-node coherence
requires compatible existing atomic transport or a separate contract approval.
The staged transaction covers signal outputs only. System logging reservations
are additional to all approved user capacity. The decision documents list
acceptance stimuli. The supplement carries approval of the design, with
implementation and hardware evidence tracked independently.
