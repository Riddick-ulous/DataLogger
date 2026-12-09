# Mandatory system information inventory — approved text only

Sources: ARCH-001 GAP04/GAP09 and its mandatory system information draft, ICD-08/11 GA-001 (ICD Rev0.5 p.24), ICD-11 health (p.18), AR45/48 and IR05.
`F` requires the information/category; `D` is the proposed periodic grouping.
No stable UUID, scalar type, rate, source-time or quality policy is assigned
in the approved text. Each blank below blocks production Catalog registration.

| Information | Source status | Producer named by contract | Type / rate / timestamp / quality | Logging |
| --- | --- | --- | --- | --- |
| Logger state, session ID, armed, triggered, pending bytes, dropped, committed, free space, oldest retained timestamp, config generation | GA-001 logger status, D field list under F obligatory system information | Logger service logically; deployment owner open | All exact fields open | Mandatory category; IDs/rates open |
| CPU and RAM usage, queue high-water, queue loss | GA-001 periodic, D; ICD-11 health | Diagnostic/system service logically; exact owner open | Open; 1–10 Hz is draft group range only | Mandatory category, exact channels open |
| CAN RX/TX, load and errors; FIFO/drop/bus-off health | ARCH GAP09 draft; GA-001 periodic, D; ICD-11 health | CAN/system service logically; exact owner open | Open; bus scope, units, clock and validity open | Mandatory category, exact channels open |
| Clock quality, drift and uncertainty | GA-001 periodic, D; ICD-11 health | Time service logically; exact owner open | Open; epoch/domain and holdover semantics open | Mandatory category, exact channels open |
| Storage capacity/status | GA-001 periodic, D; ICD-11 health | Storage/logger logically; exact owner open | Open; free-space unit/rate/quality open | Mandatory category, exact channels open |
| Battery and supply state | GA-001 periodic, D; ICD-11 health | Power service logically; exact owner open | Open; rails, units, failure semantics open | Mandatory category, exact channels open |
| Boot/reset, watchdog, deadline miss, CAN error/drop, buffer/SSD, time master/quality, supply, calibration/deployment transaction | GA-001 session core events, D list under F obligatory system information | Respective subsystem; event owner open | Event IDs, payload schema, source time and ordering open | Mandatory event category |
| Initial manifest and dataset checkpoint | GA-001 session core events, D list under F obligatory system information | Catalog/dataset service logically; owner open | Content hash and checkpoint schema open | Mandatory metadata category |

Implementable now: retain the mandatory category/event inventory and reserve
system logging capacity in admission designs. Runtime publication and MDF
acceptance need approval of the concrete [System Core V1 proposal](DR-system-logging-profile.md).
