TECHNISCHE SCHNITTSTELLENSPEZIFIKATION

# Vehicle Compute & Logging Platform
Interface Control Documents

VCLP-ICD-001  |  Revision 0.5  |  06. Dezember 2026

### Geltungsbereich und Verbindlichkeit

Implementierungsentwurf zu ARCH-001 Rev. 1.6; AR01–56 und IR01–13 freigegeben. ICD-01–14, GA-001 ab S. 23, AR39–42 ab S. 27, IR ab S. 31, GA-002 ab S. 34. F = bestätigte Funktion; D = prüfbarer Entwurf. Keine nachgewiesene Hardwareleistung.

| Status | Bedeutung |
| --- | --- |
| F | Freigegebene Anforderung aus ARCH-001; darf durch Implementierung nicht still geändert werden. |
| D | Konkreter Designentwurf dieser ICD-Revision; implementierbar, Review und Test erforderlich. |
| TBD | Bewusster Blocker für Hardware-/Release-Freeze; Eigentümer und Nachweis angegeben. |
| X | Außerhalb des initialen Umfangs oder bewusst nicht vorgesehen. |

### ICD-Register

| ID / Seiten | Vertrag |
| --- | --- |
| 01 / 2–3 | Datenmodell, Identität, Datentypen, Zeit und Quality |
| 02 / 4–5 | Application SDK, ABI, Loader und Scheduling |
| 03 / 6 | Shared Memory und Core-IPC |
| 04 / 7–9 | Ethernet-Datenpfad, Transport und Control RPC |
| 05 / 10 | CAN FD und DBC |
| 06 / 11 | Zeitbasis, PPS/PTP, RTC und Failover |
| 07 / 12–13 | Measurement, Calibration, XCP/A2L und Datasets |
| 08 / 14–15 | MDF4-Session, Trigger, Recovery und Download |
| 09 / 16 | Projekt, Deployment und Release |
| 10 / 17 | Media, Sensorik, Telemetrie |
| 11 / 18 | State Machine, Power, Diagnose, Security |
| 12 / 19 | Engineering API, SIL/FMI und SysInspect |
| 13 / 20 | Hardware-Interface und Pinmux-Gates |
| 14 / 21–22 | Ressourcenmodell, Tests und offene Entscheidungen |

<a id="source-page-02"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  02 -->

## ICD-01 · Identität und Catalog

Der [CAL-A-Nachtrag](../verification/DR-native-structured-calibration.md#cal-a--native-calibration-application)
verwendet bestehende Objekt-UUIDs, Catalog-Schemas und Deployment-Generationen
für Skalar-, Kennlinien- und Kennfeldbindungen. Der kanonische Dataset-Hash
bleibt unabhängig von der nativen Image-Repräsentation.

AR05, AR24, AR28 • F: eine logische Identität je Signal / Parameter; D: Schema und Importregeln

Der kanonische Catalog ist die einzige semantische Datenquelle. A2L-/CDF-/DBC-Modelle und native Erweiterungen werden über eine gemeinsame Objektidentität zusammengeführt. Die konkrete persistente Repräsentation bleibt ein PoC; das folgende logische Schema ist formatunabhängig. Keine zweite autoritative Definition in SysAdmin, SysInspect oder Firmware.

| Objekt / Feld | Typ / Contract |
| --- | --- |
| object_id | UUID128, dauerhaft stabil, auch bei Rename und CPU-Wechsel; nie wiederverwenden. |
| namespace / name | UTF-8, eindeutiger vollqualifizierter Name im Projekt; Aliase historisch erhalten. |
| kind | signal, parameter, curve, map, message, event, task, application, diagnostic, dataset. |
| type / shape | Skalartyp gemäß S. 3; Array-Dimensionen; Struct mit versioniertem Feldlayout; keine Pointer im Austauschformat. |
| unit / conversion | SI-kompatible Einheit, affine Skalierung raw→physical oder explizite Enum-/Table-Konvertierung. Keine implizite Einheitenumrechnung. |
| producer / source | Eindeutige App-/Treiber-ID; DBC-Quelle Bus + Message + Signal; lokale Mirrors nicht schreibberechtigt. |
| timing / validity | nominal_update_hz, min_interarrival_ns, max_age_ns, default_value, invalid_policy, event semantics. |
| parameter extra | default, min/max, access, dependency IDs, axis metadata, group, schema revision. |
| deployment_index | u16, 0…65535 für 65.536 Signal-Slots. Alle Werte gültige Indizes; kein Sentinel. Gültigkeit separat; je Catalog-Generation, nicht persistent. |
| catalog_hash | SHA-256 über kanonisch normalisiertes Manifest + abhängige Schemaobjekte; vollständiger Hash im Handshake. |

```yaml
signal:
  id: "d7dcdb6a-b0a2-4c48-9bf0-930db5081042"
  name: Vehicle.Speed
  type: f32
  unit: "m/s"
  producer: CAN1.VehicleDynamics
  nominal_update_hz: 1000
  max_age_ns: 10000000
  invalid_policy: explicit_invalid
```

Import: zuerst explizite ID, dann bestehendes Source-Mapping; Name allein ist kein Identitätsbeweis. Typ-/Unit-/Owner-Konflikte ablehnen oder manuell migrieren. Rename verändert die ID nicht. Inkompatible Semantik erfordert neue ID oder explizite Migration. Runtime-Index und A2L-Adresse werden aus dem Deployment generiert.

Abnahme: DBC+A2L-Import, Rename, MPU-Rebind, Dataset-Migration, Export/Reimport und Replay ohne unbeabsichtigte Duplikate (G0/G6).

<a id="source-page-03"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  03 -->

## ICD-01 · Werte, Quality und Zeit

D: wire primitive types und interne Value-View; F: 100 µs Logging-Auflösung, feinere interne Zeit

| Code | Typ | Wire-Länge |
| --- | --- | --- |
| 1–4 | u8, i8, u16, i16 | 1, 1, 2, 2 Byte |
| 5–8 | u32, i32, u64, i64 | 4, 4, 8, 8 Byte |
| 9–10 | f32, f64 (IEEE 754) | 4, 8 Byte |
| 11 | bool | 1 Byte (0/1) |
| 12–13 | enum32, bytes | 4 Byte; Bytes mit Längenfeld |
| 14–15 | array, struct | Schema-definiert; bounded, kein generisches RT-Heapobjekt |

Wire little-endian; keine C-Struct-Casts auf Netzwerkdaten. Floats bitgenau kopieren; NaN/Inf je Signal explizit zulassen oder Quality INVALID. Zeichenketten/Arrays maximaler Umfang im Schema; UTF-8 für Namen. Null ist ein gültiger Messwert und kein Ersatz für INVALID.

| Quality-Bit (u8) | Semantik |
| --- | --- |
| 0 VALID | Wert gültig; fehlt bei never received / invalid. |
| 1 STALE | max_age_ns überschritten; letzter Wert bleibt sichtbar. |
| 2 GAP | Sequenzlücke / Queue-Overrun erkannt. |
| 3 TIME_UNCERTAIN | Zeitmapping nicht ausreichend genau oder Domäne partitioniert. |
| 4 SOURCE_RESET | Neue Boot-ID / erneute Initialisierung. |
| 5 RANGE | Out-of-range / Sensorfehler; Validität gemäß Producer. |
| 6 SUBSTITUTED | Explizit berechneter Ersatzwert; Herkunft dokumentieren. |
| 7 RESERVED | Sender 0; Empfänger unbekannte Bits nicht als VALID interpretieren. |

```c
// Lokaler ABI-Wert, kein Wire-Struct; Layout durch ABI-Tests.
typedef struct {
    uint64_t bits;          // scalar bit pattern, low bits first
    uint64_t source_ns;     // source event time in time domain
    uint32_t source_seq;
    uint32_t epoch;
    uint8_t  quality, type;
    uint16_t reserved;
    uint32_t generation;
} vclp_value_t;             // 32 bytes, explicit align >= 8
```

Latest-value und Ereignisverlauf sind getrennt. Quelle erzeugt Source-Time; Empfangszeit wird separat für Diagnose erfasst. Signal Age = now − source_time nur bei kompatibler Domäne; sonst unbekannt und TIME_UNCERTAIN. Logger quantisiert auf 100 µs, speichert Sequenz für Ties; interne Scheduling-/Latenzmessung nie quantisieren. Epoch/Domain-Wechsel werden als Events erhalten. Unsynchronisierte Daten bleiben verfügbar und eindeutig markiert.

Kapazität: 65.536 × 64 B = 4 MiB je Vollkopie; ABI-Value 32 B, zusätzliche Timing-Metadaten, Owner und Alignment budgetieren. Keine Vollreplikationspflicht. Indexgrenze unabhängig von Logging. Siehe GA-001, S. 25.

<a id="source-page-04"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  04 -->

## ICD-02 · SDK und ABI

Der [strukturierte SDK-Nachtrag](../verification/DR-native-structured-calibration.md#proposed-additive-sdk-profile)
spezifiziert einen freigegebenen additiven Tabellenanhang für lokalen
Lookup, Einzelzugriff und Custom Active Cell. Der freigegebene skalare
ABI-1.1-Präfix und der Application Descriptor sind unverändert. Ein
öffentlicher Minor-Wechsel erfordert Layoutnachweise.

AR21/22/25 • F: statisch + ladbar; Advanced HAL; VS Code; D: C-ABI als gemeinsamer Vertrag

Anwendungscode C/C++ und Rust (no_std auf RT als Integrationsziel). A7, AArch64 und Host sind eigene Build-Targets, keine binärkompatiblen Plattformen. C-ABI verwendet feste Integerbreiten, explizite Alignment-Checks, extern C, keine C++-Objekte, Rust-Panics oder Exceptions über ABI-Grenzen. SDK-Bindings werden aus Catalog/Manifest generiert. Rust #[repr(C)] und C-Layout-Tests auf jedem Target.

```c
typedef int32_t vclp_status_t;
typedef uint32_t vclp_handle_t;
typedef struct vclp_ctx vclp_ctx_t;
typedef struct {
    uint32_t size; uint16_t abi_major, abi_minor;
    vclp_status_t (*read)(vclp_ctx_t*, vclp_handle_t,
                          vclp_value_t*);
    vclp_status_t (*publish)(vclp_ctx_t*, vclp_handle_t,
                             const vclp_value_t*);
    vclp_status_t (*param_read)(vclp_ctx_t*, vclp_handle_t,
                              void* out, uint32_t len);
    uint64_t (*now_ns)(vclp_ctx_t*);
    vclp_status_t (*can_send)(vclp_ctx_t*, const void* req,
                              uint32_t len);
    vclp_status_t (*emit_event)(vclp_ctx_t*, uint32_t id,
                               const void* data, uint32_t len);
} vclp_api_v1_t;
typedef vclp_status_t (*vclp_hook_t)(vclp_ctx_t*);
typedef struct { uint32_t task_id; vclp_hook_t step; }
    vclp_task_entry_t;
typedef struct {
    uint32_t size; uint16_t abi_major, abi_minor;
    uint8_t app_uuid[16]; uint32_t task_count;
    const vclp_task_entry_t* tasks;
    vclp_hook_t init, start, stop, shutdown;
} vclp_app_desc_v1_t;
const vclp_app_desc_v1_t* vclp_get_app_v1(void);
```

| Status | Bedeutung |
| --- | --- |
| 0 OK | Operation akzeptiert. CAN send: in Queue, nicht auf Bus bestätigt. |
| -1 INVALID / -2 NOT_FOUND | Argument/Typ/Handle ungültig bzw. nicht vorhanden. |
| -3 STALE / -4 BUSY | Snapshot ungültig bzw. gebundene Ressource ausgelastet. |
| -5 NO_RESOURCE / -6 INCOMPAT | Limit überschritten / inkompatible ABI, Schema, Hardware. |
| -7 DENIED / -8 TIMEOUT | Zugriff nicht im Profil erlaubt / Deadline oder Timeout. |
| -9 FAULT / -10 UNSUPPORTED | Lokaler Fehler / Fähigkeit nicht vorhanden. |

Handles sind beim Deployment aufgelöste lokale IDs, gültig nur für dessen Generation. read() liest den Task-Snapshot, kein Remote Request; bei STALE Wert/Flags befüllt. publish() staged Wert, wird am Ende der Task sichtbar. Fehler werden gezählt. ABI major muss gleich sein; minor nur additive Funktionen mit size-Prüfung. Große Parameter als read-only Snapshot-View mit Lebensdauer der Task, alternativ bounded copy.

D: weitere API-Funktionen trace, time_quality, signal_age, can_status, memory_pool, parameter_view per minor version; konkrete C-Header werden aus diesem Vertrag abgeleitet, nicht als bereits kompiliert behauptet. Timing-API siehe GA-001 S. 25.

<a id="source-page-05"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  05 -->

## ICD-02 · App-Lifecycle und Scheduler

Für CAL-A fixiert die
Task-Grenze die vollständige Parameterrevision für den Release. Der
[Snapshot-Vertrag](../verification/DR-native-structured-calibration.md#ownership-scheduling-and-admission) gilt
auch für Achsen, Werte, Bankfreigabe und Retire bei Deployment-Wechsel.

AR06, AR07, AR21–23 • Fixed Priority, statische Core-Zuordnung, vier exklusive User-Kerne

```yaml
app_id: VehicleDynamics.EKF
version: 1.0.0
abi: {major: 1, minor: 0}
target: armv7a-rt-hardfloat  # actual triple pinned after BSP test
profile: standard
placement: {node: RT_A, core: 1}
resources: {ram_bytes: 1048576, stack_bytes: 32768}
tasks:
  - {id: 1, kind: cyclic, period_us: 500, phase_us: 100,
     deadline_us: 400, wcet_us: 150, priority: 10,
     miss_policy: skip_and_mark}
inputs: [Vehicle.Speed, Vehicle.YawRate]
outputs: [Vehicle.SlipAngle]
parameters: [VehicleDynamics.EKF.Noise]
```

| Schnittstelle | Vertrag |
| --- | --- |
| Lifecycle | load → validate → init → start → running → stop → shutdown → unload. Fehler → fault/recover. init darf allokieren; stop begrenzt; kein unload solange Task läuft. |
| Loader | Statisch: Descriptor in Linker-Tabelle. Ladbar: ELF relocatable/PIC-Kandidat, explizite Relocation-Allowlist, Symbol-Imports nur ABI; keine unaufgelösten Referenzen. Validate vor Aktivierung. |
| Cyclic | Release = epoch_anchor + phase + k·period. Deadline relativ zum Release. Höhere logische Prioritätszahl zuerst; RTOS-Mapping separat. |
| Event / Trigger | Min-interarrival, Max-Events/s und Queue-Tiefe verpflichtend. Overflow zählt; coalesce/latest nur wenn deklariert. |
| Background | Niedrigste Priorität und budgetiert; nie blockierende kritische Tasks; keine unbudgetierten Callback-Ketten. |
| Input / output | Read-only Snapshot zu Taskbeginn; Ausgaben als Generation am Ende veröffentlichen. Keine globale Kohärenz ohne explizite Gruppe. |
| Overrun | Ziel: log + miss policy (skip, hold/invalid output, stop/restart App). Harte Unterbrechung einer hängenden Task nur bei nachgewiesener RTOS/Watchdog-Fähigkeit. |
| Advanced / unrestricted | Direkte HAL, Register, IRQ, DMA, RTOS/Firmware erlaubt. Manifest markiert betroffene Garantien als nicht zugesichert; kein stiller Standard-Admission-Pass. |

Admission: WCET + Jitter + Blocking + höher priorisierte Interferenz inklusive Eventbursts. Kein automatisches Live-Migrieren; Optimierer schlägt neue Platzierung offline vor. Kein Systemdienst wird auf die vier User-Kerne verschoben. Task-Ketten erhalten eigene End-to-End-Deadline; CAN-500-µs-Vertrag misst Verfügbarkeit, nicht nächste Task-Aktivierung.

TBD: ELF-Loader, A7-Boot, FPU-ABI, Cache-/MMU-Schutz, Rust-Target und IRQ-Routing. Bis dahin statischer C-Referenzpfad mit demselben ABI-Vertrag.

<a id="source-page-06"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  06 -->

## ICD-03 · Shared Memory und Core-IPC

CAL-A verwendet lokale
Images und überträgt keine nativen Zeiger. Die geprüfte Ownership- und
Cache-Übergabe für vorbereitete Daten richtet sich nach ICD-03 und dem
[CAL-A-Nachtrag](../verification/DR-native-structured-calibration.md#ownership-scheduling-and-admission).

AR05/06/26 • D: statische Regionen und SPSC-Ringe; physische Adressen TBD

Pro RK3506 existieren drei RTOS-Instanzen. Der Systemkern besitzt Peripherie und die autoritativen CAN-/Remote-Updates; User-Kerne publizieren eigene Outputs über dedizierte Queues. Kein gemeinsamer Heap, keine unkontrollierten Multi-Writer-Objekte. RAM-Adressen generiert der Linker aus dem gemeinsam versionierten Layout; kein physisches Offset vor G1-Freigabe.

| Region (je SoC) | Inhalt / Ownership |
| --- | --- |
| Control / manifest | Magic, ABI, size, generation, boot IDs je Core, feature bits, region table. Systemkern initialisiert vor READY. |
| System → User 1/2 | Pro Consumer SPSC-Input-/Event-Ring; System schreibt, User liest. Lokaler privater Snapshot pro User-Core. |
| User 1/2 → System | Je Core eigener Output-/CAN-TX-/Event-Ring. User schreibt, System liest. Keine gegenseitige Schreibberechtigung. |
| Calibration staging | Immutable active snapshots; System schreibt freie Bank, User quittiert Generation. Alte Bank erst nach Reader-Quiescence wiederverwenden. |
| Diagnostics | Single-writer counters pro Core; Statuskopie auf Systemkern. Keine globalen Locks im Fast Path. |
| DMA / Ethernet | Separater Bereich, Systemkern exklusiv. Cache- und DMA-Mapping nach BSP-Test; keine App-Pointer in DMA-Deskriptoren. |

```c
// Each index on a separate cache-line (alignment TBD by BSP).
struct ring_control {
    alignas(CACHELINE) atomic_u32 head; // producer-owned
    alignas(CACHELINE) atomic_u32 tail; // consumer-owned
};
// N power of two, N < 2^31; counters wrap modulo 2^32.
// Producer: if head-tail == N -> FULL; write slot[head&(N-1)];
//           release-publish head+1 after payload visible.
// Consumer: acquire head; read slot[tail&(N-1)];
//           release-publish tail+1 after copy complete.
```

Atomics auf gemeinsam kohärentem Mapping und passende ARM-Barrieren sind Voraussetzung. Falls nicht kohärent, Cache-Clean/Invalidate inkl. Barrieren oder non-cacheable Shared Region verwenden; beide Wege messen. Kein 64-bit-Atomic auf A7 voraussetzen. Boot-ID/Generation prüfen, Ring erst nach beidseitigem Reset-Handshake neu initialisieren.

Überlast: niemals still überschreiben. Für Events und Rohdaten FULL melden, Sequenzlücke loggen und Fault-Zähler inkrementieren; Latest-only kann einen explizit als coalesced markierten Wert nachreichen. User-Task wartet nicht auf Ring-Space. Mailbox/IRQ ist nur Wakeup, Shared Memory ist Datenquelle; Polling-Fallback mit Budget.

Test: Wraparound, volle/leere Queues, beide Core-Resets, Cache-/DMA-Stress, CRC-Testmuster, Race-Test auf echter A7-Hardware. Ringgrößen über Ressourcenmanifest, nicht durch dynamisches Wachstum.

<a id="source-page-07"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  07 -->

## ICD-04 · Ethernet-Topologie und Wire-Header

AR02/26 • F: getrennte physische Domänen; D: IPv4/UDP binärer Fast Path, MTU 1500

| Netz / Teilnehmer | Adressvorschlag (D), Verwendung |
| --- | --- |
| Direkter RT-Link | 10.77.0.0/30: RT-A .1, RT-B .2. UDP RT_DATA, Time/Peer-Heartbeat; kein Routing. |
| Internes Switch-LAN | 10.77.1.0/24: RT-A .11, RT-B .12, Linux .1; weitere Slots reserviert. UDP Bulk, TCP Control, PTP. |
| Externer Serviceport | Separate konfigurierbare IP / DHCP, FindSys; keine Bridge zum RT-Netz. WLAN/LTE separat. |
| Ports (Vorschlag) | UDP 47000 RT, 47001 Bulk, 47002 Peer Management; TCP 47010 Control. XCP-Endpunkt separat konfiguriert; PTP Standardtransport. |

Wire-Header 48 Byte, Little Endian, feste Offsets; keine IP-Fragmentierung. IPv4 ohne Optionen: 1500 − 20 − 8 − 48 = 1424 Byte Payload maximal. Pakettyp und Stream bestimmen Recordformat. Header-CRC32C über Header (CRC-Feld 0) plus Payload.

| Offset | Typ / Länge | Bedeutung |
| --- | --- | --- |
| 0 | 4 B | Magic ASCII VCLP |
| 4 | u8 × 4 | major=1, minor=0, type, flags |
| 8 | u8 × 2, u16 | src_node, dst_node (0xFF broadcast), stream_id |
| 12 | u32 | catalog_generation; vollständiger Hash per HELLO |
| 16 | u64 | source_boot_id, neu je Start, Kollision vermeiden |
| 24 | u32 | packet_seq; je Stream/Boot; modulo 2^32 |
| 28 | u32 | time_epoch; Domänen-UUID im Handshake |
| 32 | u64 | base_time_ns; Source-Time im zugehörigen Epoch |
| 40 | u16 × 2 | payload_len, record_count |
| 44 | u32 | CRC32C (Castagnoli), LE gespeichert |

Types: 0x01 RT_FAST32, 0x02 RT_EXT, 0x10 LOG_GROUP, 0x11 CAN_RAW, 0x12 EVENT, 0x13 STATUS, 0x20 HELLO, 0x21 HEARTBEAT. Andere Werte reserviert. Flags: bit0 retransmit (nur Bulk), bit1 epoch/quality degraded, übrige 0. node: 1=A, 2=B, 3=Linux; 4–254 reserviert. Verwerfen bei falscher Länge, CRC, Major, Quelle, Generation oder Schema. Kein Packet-ACK im zeitkritischen Fast Path.

CRC32C nur Integrität, nicht Authentifizierung. CRC-Testvektor ASCII 123456789 → 0xE3069283. Wire-IDs, Ports und private IPs sind Entwurf, nicht freigegebene Zuteilungen.

<a id="source-page-08"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  08 -->

## ICD-04 · RT-Datagramme und Lastbudget

D: kompakter Fast Path; F: 500 µs CAN→User-Store, 35/70 % reguläre Linkbudgets

| Record | Layout (Byte, little endian) |
| --- | --- |
| RT_FAST32 / 8 B | u16 slot (0–65535), u8 quality, u8 delta_us (0–255), u32 value_bits; Typ per Catalog. timestamp = base_time_ns + delta_us × 1000; Delta auf ganze µs abrunden. |
| RT_EXT / 16 B | u16 slot, u8 quality, u8 type, u32 delta_ns, u64 value_bits; skalare ≤64 bit; Typ gegen Catalog prüfen. |
| LOG_GROUP | 16 B Gruppenheader: u16 group_id, u16 sample_count, u32 first_sample_seq, u32 period_ns, u16 row_bytes, u16 flags; danach feste Zeilen gemäß Group-Schema. Header base_time_ns = erste Zeile; event group enthält Zeitdelta je Zeile. |
| CAN_RAW | Variabler Record siehe ICD-05: 24 B Header + DLC-Payload, auf 4 B ausgerichtet. |
| EVENT / STATUS | Längenbegrenzte, schema-gebundene Records: u16 event_id, u16 len, u32 delta_ns, payload; 4-B-Padding null. |

LOG_GROUP: je Datagramm genau eine Gruppe (record_count=1). flags bit0 = event row; sonst periodic. Row: optional u32 delta_ns (Event), dann für jeden im Group-Schema geordneten Scalar dessen native LE-Bytes + 1 B Quality; ohne Padding. Periodisch: t=base+k·period_ns, period_ns>0; Event: period_ns=0. sample_count×row_bytes+16 = payload_len. Bei Row >1408 B Gruppe in Subgruppen aufteilen; gemeinsamer Capture-Event/Sequenz für Rekonstruktion. Werte mit älterer Source-Time als Samplezeit benötigen separate Source-Time/Age-Kanäle im Schema. Keine Freshness vortäuschen.

RT-Batches spätestens 100 µs nach erstem Update senden (D). Bei vollem Paket oder Delta außerhalb Bereich sofort abschließen; maximal 178 FAST32-Records pro Datagramm. FAST32 ist ein kompakter Wire-Pfad, nicht die interne Timerauflösung. Per-stream Sequenz; Empfänger verwirft veraltete/duplizierte Pakete, markiert Gaps; nach Boot-/Epoch-/Generationwechsel neue HELLO und Initialsnapshot. Kein Warten auf Retransmit für RT; aktuelle Daten haben Vorrang. Bulk darf aus eMMC/RAM wiederholt werden; Dedupe via Stream + Boot-ID + Sequenz.

| Lastfall | Berechnung / Wire-Rate |
| --- | --- |
| 100M, RT 100-µs-Batch | Ungetaggt: 38 B Ethernet inkl. FCS/Preamble/IFG + 28 B IP/UDP + 48 B VCLP = 114 B Overhead. |
| 250k Updates/s, 25/Batch | (25×8 + 114)×10.000×8 = 25,12 Mbit/s (je Richtung). |
| 500k Updates/s, 50/Batch | 41,12 Mbit/s; überschreitet 35-%-Planbudget. ≈404.375/s bei ideal 1 Paket/100 µs. |
| Bulk 1424 B Payload | 6,72 MB/s × 8 × 1538/1424 ≈ 58,07 Mbit/s pro RT bei vollen Paketen; kleine Pakete erhöhen Last. |
| 100M Blockierung | Max. Ethernet-Frame (1538 B inkl. Wire-Overhead) ≈123 µs bei 100M. Ohne Frame Preemption ein nicht unterbrechbarer Sendeblock. |

Regelbudget umfasst PTP/Control und Wire-Bytes, nicht nur Payload. Reserve für Burst, Scheduler, DMA, Short Frames und Retry. Eigene priorisierte TX-Queues; RT-Link keine Bulk-Übertragung. 500 µs nur nach Messung (G2/G3); ggf. Batchzeit, MTU und Queue-Limits anpassen. Full Duplex separat je Richtung budgetieren.

5 B/Logging-Sample ist Auslegungswert bei gruppierter Speicherung; nicht als garantiertes Wire-/MDF4-Recordformat anzusehen.

<a id="source-page-09"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  09 -->

## ICD-04 · Control, Discovery und Wiederanlauf

D: zuverlässiger Control-Kanal; kein eigener TCP-Stack; Transport durch RTOS/Linux

TCP Control: length-prefix, danach UTF-8 JSON für Management (nicht RT). Länge u32 LE ohne Prefix, max. 256 KiB pro Nachricht (D), größere Bundles als Datei-/Chunk-Transfer. Nachrichten mit request UUID, method, version, generation, deadline/timeout, params. Antwort mit gleicher ID, status, result oder error. Idempotente Requests dürfen wiederholt werden; Schreibtransaktionen deduplizieren persistent über transaction ID, nicht über TCP-Verbindung.

```text
{"id":"<uuid>","v":1,"method":"cal.prepare",
 "generation":42,"params":{"tx_id":"<uuid>",
 "base_dataset":"sha256:...","target_dataset":"sha256:...",
 "activate_ns":"34000000000","epoch":3}}
{"id":"<uuid>","status":0,"result":{"state":"PREPARED"}}
// u64 ns/large integers in JSON as decimal strings; no JS rounding.
```

| Methodengruppe | Funktion |
| --- | --- |
| system.hello / capabilities | ABI, Protocol, Catalog hash, Node/Boot ID, firmware, capacity, active deployment, time domain; Reject bei inkompatiblem Major. |
| stream.subscribe / unsubscribe | IDs, max rate, coherence, class, loss policy; Ressourcencheck, generation und effective rate zurückgeben. |
| stream.snapshot / status | Initial-/Rejoin-Snapshot, last sequence, gap counters, queue peaks. Bulk range request nur solange retained. |
| cal.* | prepare, commit, abort, status, read, apply; siehe ICD-07. Kein beliebiges Remote-Memory-Write. |
| deploy.* | stage, validate, activate, verify, rollback, status; siehe ICD-09. |
| log.* / diag.* | start/stop/trigger/status/list, read range; diagnostics, event subscription, fault clear. |
| app.* / time.* | start/stop/status; time status/mapping; keine synchrone RPC im User-Code. |

P1: lokales vertrauenswürdiges Netz. Discovery per UDP im Service-LAN (FindSys), Antwort mit device UUID, Version, Service-Endpoint und capabilities; keine Cloud. Keine automatischen Schreiboperationen per Broadcast. Heartbeat-Intervalle: RT-Peer 10 ms als D; Linux/Management 1 s. 3 ausbleibende RT-Heartbeats → peer suspect; tatsächliche Masterentscheidung nach ICD-06. Reconnect immer HELLO + Generation-/Deployment-Abgleich; kein Wiederanwenden alter Schreibbefehle ohne Statusabfrage.

TBD: konkrete XCP-/HTTP-Serviceportzuweisung, RTOS-TCP-Stack und RAM/CPU-Kosten. Backpressure, Replay-/Duplicate-/Timeout-Tests und Version-Fuzzing vor Release.

<a id="source-page-10"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  10 -->

## ICD-05 · CAN FD und DBC-Contract

AR03 • F: 4 native CAN FD, 1/4 Mbit/s BRS, 100 % DLC8; 8 Mbit/s/4 SPI-Kanäle optional

| ID / Vertrag | Festlegung |
| --- | --- |
| Bus IDs | 0,1 = RT-A nativ; 2,3 = RT-B nativ; 4,5 = RT-A SPI; 6,7 = RT-B SPI. Stabile physische Zuordnung über Hardwaremanifest. |
| CAN config | arb_bitrate, data_bitrate, FD enable, BRS, ISO mode, sample points/SJW, termination, listen-only, acceptance filter, bus-off policy. Timing vom realen Clock-Tree berechnen. |
| RX | ISR drain FIFO → vorallokierter Ring → generierter Decode → Signal Store → IPC. Keine printf/Heap/Blocking im ISR; Timestamp-Ereignis RX-Ende oder kalibrierte Approximation markieren. |
| TX | Nichtblockierend via bounded queue; deadline_ns, earliest_ns, priority, request_id. Ergebnis QUEUED/SENT/EXPIRED/BUS_OFF/DROPPED. Bus-Arbitration separat messen, keine allgemeine TX-Zeitgarantie. |
| DBC | Key Bus, CAN ID, IDE; Bitposition, byte order (Intel/Motorola), sign, factor/offset, multiplexing, Typ/Range. Unknown frames bleiben Raw; DBC revision im Manifest. |
| Errors | FIFO overflow, error counters, bus-off, restart events, invalid/stale Signals. Rx-raw logging unabhängig vom Decode-Erfolg. |

### CAN_TX-Request und CAN_RAW-Record

CAN_TX API-Request (96 B, LE): u64 earliest_ns (0), u64 deadline_ns (8), u32 request_id (16), u32 can_id (20), u8 bus_id (24), u8 dlc (25), u8 flags (26), u8 payload_len (27), u8 priority (28), 3 B reserved (29), 64 B payload (32); nicht genutzte Bytes 0. Zeitwerte in aktueller Domain/Epoch; bei Epoch-Wechsel queued TX neu prüfen. RX-Header folgt.

| Offset | Feld |
| --- | --- |
| 0 / 4 | u32 record_seq / u32 timestamp_delta_ns relativ zu Paketbasis |
| 8 | u32 can_id; nur 11/29 Identifier-Bits, keine Flags darin |
| 12 / 13 / 14 / 15 | u8 bus_id / u8 dlc (0–15) / u8 payload_len / u8 flags |
| 16 / 17 / 18 | u8 quality / u8 error_code / u16 reserved=0 |
| 20 | u32 tx_request_id (0 für RX bzw. falls nicht verfügbar) |
| 24… | payload_len Byte, Padding auf 4 Byte null; DLC8 → 32 B, DLC64 → 88 B |

Flags bit0 IDE, bit1 FDF, bit2 BRS, bit3 ESI, bit4 RTR (klassisch), bit5 TX, bit6 ERROR_EVENT, bit7 reserved. DLC→len: 0–8 direkt, 9–15 → 12/16/20/24/32/48/64. Klassisches RTR hat keine Payload; Error Events haben separat versionierte Fehlersemantik. Empfangene Frames niemals allein anhand Länge als FD klassifizieren.

Messpunkte G2: externes Referenz-RX-Ende vs lokales/Remote-Store-Publish inkl. tatsächlichem Signalwert. Keine Verluste im spezifizierten Lastprofil, max ≤500 µs; nicht nur Mittelwert. Native und SPI separat.

<a id="source-page-11"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  11 -->

## ICD-06 · Zeitbasis, Masterwechsel und RTC

Der CAL-B/C-Nachtrag
verwendet für Scheduled Apply unverändert LOCKED, Domain/Epoch,
Teilnehmerbereitschaft und die zugelassene Task-Grenze. CAL-D hält
tatsächliche lokale Aktivierung und Mappingqualität nachvollziehbar.
Siehe [Calibration-Nachtrag](../verification/DR-native-structured-calibration.md).

AR04 • F: GNSS-unabhängiger Betrieb, A/B masterfähig, PPS/PTP, batteriegepufferte RTC

Alle Knoten besitzen lokale monoton laufende Counter. Sessionzeit = affine Abbildung local_counter → domain_ns. UTC ist separates Mapping, mit Validität, Unsicherheit und Leap-Information. RTC liefert Kaltstart-Referenz, GNSS validiert und kalibriert sie. GNSS-Ausfall darf weder Compute noch relative Synchronisation stoppen. PTP über RT-Link und interne Switch-Domäne; pro MAC PHC/Capture und Korrelation zum Scheduler-Timer testen.

| TimeStatus (logisch) | Contract |
| --- | --- |
| domain_id / epoch | UUID128 für Session-Zeitdomäne, u32 Epoch pro Master-/Mapping-Generation; Epoch-Änderung ist kein Zeitreset. |
| master / term | Node ID, boot ID, election term; eindeutiger Master je erreichbarer Domäne. |
| mapping | local_tick0, domain_ns0, rate correction (signed ppb), uncertainty_ns, last_sync_ns. Mapping-Wechsel ohne Rückwärtssprung. |
| absolute reference | UTC_ns bzw. UTC+leap metadata, source GNSS/RTC/HOLDOVER/NONE, validity; nicht für Scheduler verwenden. |
| quality | LOCKED / ACQUIRING / HOLDOVER / PARTITIONED / INVALID; ≤10 µs relative Abweichung als Ziel, nicht bewiesen. |

Normal: A initial bevorzugt, B folgt; beide empfangen PPS und GNSS/RTC-Referenz soweit physisch verfügbar. Standby übernimmt nach Peer-Loss und Prüfung zweiter Netzdomäne, erhält letzten Zeitmapping-Stand. Neustart A tritt als Client bei; kein automatisches Failback. Bei Partition ohne eindeutigen Nachweis können beide Domains autonom weiterlaufen; markieren PARTITIONED, neue Domain-ID falls nötig, keine global atomaren Calibration-/Deployment-Commits. Beim Rejoin term/boot/domain vergleichen, eindeutig Master bestimmen und Mapping dokumentiert korrigieren; historische Zeiten nicht umschreiben.

| Betriebsfall | Aktion / Grenze |
| --- | --- |
| PPS fehlt | PTP-Holdover, lokale Frequenzschätzung; optionaler Master-SYNC-Ausgang später, niemals zwei Treiber. |
| RTC ungültig | Relative Zeit ab Boot; absolut unbekannt. RTC nicht ohne Validierung überschreiben. |
| GNSS zurück | UTC-Mapping korrigieren, RTC nach stabiler gültiger GNSS-Zeit aktualisieren; keine rückwärts laufende domain clock. |
| Failover | D: heartbeat 10 ms ×3 suspect; Umschaltzeit und maximaler Slew/Unsicherheit TBD aus Messung; kein 30-ms-Failover versprochen. |
| Scheduled apply | Nur gleiche Domain/Epoch, LOCKED und ausreichende Vorlaufzeit; bei Masterwechsel vor Arm abort/reprepare. |

G3: Capture-Genauigkeit, PHY/Switch-Asymmetrie, GNSS-/PPS-Ausfall, Kaltstart nur RTC, A-Crash/B-Übernahme, A-Rejoin, beidseitige Partition, Monotonie. 100 µs Logging-Auflösung ≠ absolute Zeitgenauigkeit.

<a id="source-page-12"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  12 -->

## ICD-07 · Measurement und XCP/A2L

AR14/27 • F: CAL01–27, lokale Engines / zentraler XCP-Endpunkt; D: API und Capture-Contract

XCPlite/A2L bevorzugt. Lokale Erfassung an Task-/Systemevents; RK3576 verteilt Capture-Blöcke nur bei identischer Semantik gemeinsam. SysAdmin individuelle Sessions; SysInspect ein Fahrzeug-Telemetriestream mit LAN-Relay. Zentraler XCP-Endpunkt ohne unkontrollierten Remote-Speicherzugriff auf A7.

| Objekt / API | Contract |
| --- | --- |
| MeasurementSubscription | id, signal IDs, mode periodic/event, requested rate, source event ID, max latency, coherence group, output sink, loss policy. Admission bestätigt effective rate, stream und generation. |
| CaptureBlock | event ID, source node/boot, time domain/epoch, source timestamp, generation, sequence, typed values + quality; immutable nach Publish. |
| XCP mapping | A2L MEASUREMENT/CHARACTERISTIC/AXIS_PTS und DAQ EVENT je geeignetem Task-/Systemevent. Virtual address → lokale ID, Page/Segment → Dataset Group; Mapping an Catalog + Deployment binden. |
| XCP DAQ | Dynamische DAQ-Listen / Events nur soweit Writer und Ressourcen es erlauben. Keine scheinbar synchronen Samples aus unabhängigen Mirror-Timestamps; Zeitqualität mitteilen. |
| XCP Calibration | Zugriffe auf Working Page bzw. klar deklarierte aktive Page; Writes über dieselbe Validierung/Transaction Engine. Live-Write-Semantik mit Fremdtools im PoC testen, nicht stillschweigend erfolgreich quittieren. |
| A2L / CDF | A2L Import/Export und CDF Dataset-Kandidat; Extensions und Version-Mapping über kanonischen Catalog. Keine proprietäre Toolpflicht. |
| Foreign XCP Client | Ausbau: DAQ/Measurement externer ECUs; eigenes CAN-/Ethernet- und CPU-Budget, keine implizite RT-Garantie. |

Measurement-Subscriptions separat von Loggingtable/Telemetrie. Änderungen am Layout wirken nur auf dessen Abos. Vor Aktivierung Admission; keine Drosselung laufender zugesagter Aufzeichnung. Deduplizierung nur bei gleicher Quelle, Zeit und Sampling-Semantik. Siehe S. 23.

Kompatibilitätstest: Referenz-XCP-Client, A2L generieren/importieren, DAQ mit mehreren Raten, Read/Write von Scalars/Curves/Maps, Page-Switch, Task-synchrone Erfassung und Zeitqualität. Vergleiche XCPlite-basierte Runtime gegen native Adapter-Alternative; Bibliotheksversion, Lizenz und ARM-Port erst danach festlegen.

Quellenkandidaten: https://github.com/vectorgrp/XCPlite ; https://github.com/DanielT/a2lfile ; https://www.asam.net/standards/detail/mcd-1-xcp/ ; CDF siehe ARCH-001 Kap. 30. Keine Lizenzfreigabe durch diesen ICD.

<a id="source-page-13"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  13 -->

## ICD-07 · Datasets und Calibration-Transaktionen

Der
[CAL-B/C-Nachtrag](../verification/DR-native-structured-calibration.md#cal-b--complete-dataset-transfer-and-activation)
konkretisiert vollständigen Transfer, Offline-Validierung, Bankvorbereitung,
lokale Aktivierung, Rollback und autorisierte begrenzte Patches. Der
verteilte Prepare/Arm/Verify/Reconcile-Vertrag im folgenden Abschnitt
bleibt maßgeblich.

F: alle 27 CAL-Funktionen; D: transaction state machine und APIs

Dataset immutable, ID = SHA-256 des kanonisch normalisierten Inhalts inkl. Schema-ID. Branch = versionierter Verweis. Reference/Working/Active getrennt; Working-Edits erst bei Apply wirksam. Compare nach IDs/Werten, Three-Way-Merge mit Konfliktliste, typ-/einheitenbewusste Migration. Parallele Live-Edits: Objekt- und Dependency-Revisionen gemäß S. 29; Coordinator serialisiert nur kurze Snapshot-Commit-Abschnitte, nicht die Engineer-Sessions.

| API | Semantik |
| --- | --- |
| dataset.create / diff / merge / branch | Neue immutable Version, Unterschied, Three-Way-Merge, Branch-Ref. Konfliktliste; keine implizite Aktivierung. |
| dataset.freeze / migrate / validate | Persistieren und Versionieren; Mapping alte→neue IDs/Typen/Units; Constraints und Dependency-Graph prüfen. |
| cal.prepare(tx, base, target, time) | Coordinator validiert Objekt-/Dependency-Revisionen und Patch gegen aktuellen Stand (S. 29). Teilnehmer erhalten resultierende Base-/Target-Hashes, Catalog/Deployment, Deadline, domain/epoch; freie Bank reservieren; READY/REJECT. |
| cal.commit(tx) / abort(tx) | Coordinator journaled decision. Commit nur nach allen READY; Arm mit ausreichendem Vorlauf und guter Zeitqualität. Abort vor irreversiblem Arm; danach Reconcile. |
| cal.status(tx) / rollback | PREPARED / ARMED / APPLIED / ABORTED / IN_DOUBT / FAILED; tatsächliche Aktivierungszeit je MPU; Rollback = neue Transaktion zum früheren Dataset. |
| cal.bookmark / history / replay | Sessionzeit, aktiver Hash, Task-/App-Kontext, alte/neue Werte und Tx-ID; SysInspect rekonstruiert an jedem gültigen Zeitpunkt. |
| map / curve edit | Achsen + Dimensionen + Werte als zusammenhängende Gruppe; Active Cell aus tatsächlichen Lookup-Inputs/Indices/Weights am Task-Event. |

Lokale Aktivierung: Pointer-/Bankwechsel an definierter Task-Grenze; read-only Snapshot pro Task. Bei Scheduled Apply muss die gewünschte Zeit mit Task-Phasen vereinbar sein; ansonsten Ablehnung oder explizit deklarierter Aktivierungskorridor. Vorlauf/Max-Skew nach Messung (TBD). Verteilte Transaktion kann bei Crash/Partition nach Commit partiell aktiv werden: niemals globale Atomizität behaupten. Teilnehmer melden IN_DOUBT, betroffene Outputs gemäß App-Policy invalid/hold/stop; auf Rejoin Status und Journal vergleichen, keine automatische widersprüchliche Neuaktivierung.

Persistente Journal-Einträge: tx_id, base/target hashes, participants, planned domain/time, prepare/commit/abort, per-node applied time und outcome. Separat APPLY (RAM), FREEZE (dauerhaft) und ROLLBACK. Calibration History enthält tatsächliche Aktivierung, nicht nur UI-Edit-Zeit. Start- und Pre-Trigger-Checkpoints enthalten sämtliche relevanten aktiven Datasets.

G6: konkurrierende Edits, Dependency-Verletzung, CDF Round-trip, Branch/Merge, Stromausfall zwischen Prepare/Commit, Masterwechsel, Rejoin, XCP-Fremdtool, SIL identischer Datenstand. Kein Netzwerk-/Mutex-Wait im Parameter-Lesepfad.

<a id="source-page-14"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  14 -->

## ICD-08 · MDF4 und Session-Modell

Der [R05-Freigabenachtrag](../verification/recording-research/R05-approval.md)
gestattet den nativen MDF-4.20-Shadow-Pfad mit begrenztem Blockadapter und
dem versionierten A/B/C-Aufzeichnungsvertrag. Die bestehende Referenz bleibt
Standard bis zur separaten Freigabe. Durability und Retention gelten weiter.


Der [CAL-D-Nachtrag](../verification/DR-native-structured-calibration.md#cal-d--recording-and-reconstruction)
definiert D1 Start-Checkpoint, D2 Aktivierungsverlauf ohne Publikation,
D3 Operating Point und D4 Active Cell. Segment-Anker und Artefakthashes
erlauben unabhängige Rekonstruktion. Das System Core V1 Event-Envelope
bleibt bestehen.

AR08/09/30 • F: MDF4 nativ; 4.2 Startkandidat / 4.3 Ziel nach Bibliotheksnachweis

Greenfield: MDF4 nativ, kein DLG2-Writer/Reader, keine Legacy-Projektmigration. Funktionale Ideen aus früherem Logger können als Referenz dienen. Physische Session aus standardkonformen MDF4-Segmenten plus Sidecars. mdflib als Writer-, asammdf als Reader-Kandidat; MDF 4.3 nach Bibliotheksnachweis.

| Session-Artefakt | Inhalt und Mapping |
| --- | --- |
| manifest.json | session_id, project/variant, deployment hash, Catalog hash, time domain, start/end, MDF version, segment list/checksum, referenced datasets/media, status OPEN/COMPLETE/RECOVERED/INCOMPLETE. |
| segment_NNNNNN.mf4 | Standard-MDF-Channel-Groups mit gemeinsamer Zeitachse je Rate/Source-Event; native Datentypen, Quality als Invalidation/zusätzliche Channels. CAN Bus Logging mit unterstütztem Standardlayout. |
| Calibration / System Events | Events und/oder typisierte Event-Channel-Groups mit Tx/Boot/Epoch/Source IDs; komplexe Daten als versionierte standardkonforme Attachments oder Sidecar referenziert. |
| datasets / catalog | Initiale und periodische Dataset-/Manifest-Checkpoints; A2L/CDF bzw. native Extensions; Content-Hashes. Historische Rekonstruktion auch nach Pre-Trigger. |
| media | Segmentierte Video-/Audio-Dateien, Container mit Crash-Recovery-Eignung, Frame/PTS→Source-Time-Mapping und Drop-Marker. |
| session_index | Rebuildbarer Zeit-/Segmentindex; keine zweite autoritative Messdatenquelle. Standard-MDF-Indexierung bevorzugen. |

### Loggingtable – logischer Contract

```yaml
id: HighRateDynamics
channels: [Vehicle.Speed, Vehicle.SlipAngle]
mode: periodic       # change, delta, event, conditional, burst, raw
rate_hz: 2000
max_event_rate_hz: 2000
sampling: latest     # or source_event, never imply fresh data
pre_trigger_s: 60
post_trigger_s: 60
trigger_id: BrakeEvent
storage: mdf4
quality: preserve
```

Periodic nutzt deterministische Rate und hält letzten Wert samt Age/Quality; source_event zeichnet echte Updates. On Change/Delta mit typed comparison, Hysterese, NaN-/Quality-Policy, Max-Interval und Max-Eventrate. Conditional Edge/Level und Re-Trigger im Trigger-Manifest. Storage-/Measurement-/Telemetrierate getrennt. Pflichtsystemsatz und Trigger-API siehe S. 24.

MDF4-Artefakte müssen mit unabhängigen Readern lesbar sein. Native Zusatzsemantik darf Fremdreader nicht zum Absturz bringen; Import-/Exportverluste werden explizit gemeldet.

<a id="source-page-15"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  15 -->

## ICD-08 · Pre-/Post-Trigger, Recovery und Download

F: 60 s Pre, 60 s Post, 60 s Power-Off; IR05: Hybrid-PoC früh in P1

| Operation | Semantik |
| --- | --- |
| log.configure(spec) | Admission für Kanalzahl, Sample-/Eventrate, Speicher, Link und CPU; neue Generation an Grenze aktivieren. |
| log.start / stop | Neue Session UUID + initialer vollständiger Snapshot; Stop finalisiert und quittiert tatsächlich abgeschlossene Segmente. |
| log.trigger(id, t) | Schützt [t−60 s, t+60 s]; event-time, tatsächliche verfügbare Prehistory und Quality speichern. Re-Trigger D: überlappende Fenster vereinigen; keine Doppelkopie. |
| log.status / list | State, queued/committed bytes, segment list, drops, free space, oldest retained timestamp, storage health. |
| log.download | Unveränderliche committed Segmente per Range-Read/HTTP; Segment-Hash, Wiederaufnahme. Open-Segment nicht als abgeschlossen anbieten; optional Live-Stream separat. |
| power_off | Bei Versorgungsausfall 60 s weiter erfassen, dann Flush/Finalisierung und Shutdown; Reserve für Flush und Brownout-Sonderfall. Externe Sensoren ggf. nicht mehr versorgt. |

RAM-only als begrenzter Einstieg: immutable Capture-Blöcke pinnen; Admission berücksichtigt Rückstand und gepinnte Fenster. Modell: 17,478 MB/s × 60 s ≈ 1.049 MB; 512 MiB reichen nicht für dieses Profil. Hybrid-PoC früh in P1; keine stille Kürzung der 60 s. Maximalprofil einschließlich Pflichtsatz und Raw-Mix separat messen.

Hybrid: segmentierter SSD-Ring mit konfigurierbarer Segmentdauer (D: 10 s Startwert). Maximalprofil ≈175 MB/Segment; Trigger schützt Segmente und relevante Checkpoints. Bei Commit: MDF finalisieren, Flush/fsync, Checksum/Manifest atomar aktualisieren, Verzeichnis-Metadaten synchronisieren. Bei Boot Scan + Validierung, unvollständiges Segment nach Writer-Fähigkeit recovern oder als Lücke markieren. fsync/SSD-Cache-Verhalten per Power-Cut testen, keine garantierte Verlustgrenze aus Segmentdauer allein ableiten.

Storage full: reservierter Platz für Manifest/Fehler/Finalisierung; nur ungeschützte Ringsegmente überschreiben. Stopp betroffener Aufzeichnung und expliziter Gap/Storage-Fault statt Compute-Blockade. RT-Fallback: bounded RAM/eMMC-Spool bei Linux-Ausfall, sequenziertes Nachliefern nach Rejoin; Retention und lokaler Verschleiß zu messen.

G5/G8: 32.768×1 Hz und 1.024×2 kHz, gemischte Rates, 60/60 s Trigger inkl. Calibration-History, Power-Off 60 s, Download parallel, Power-Cut/SSD-full/slow, unabhängiger MDF-Reader. RAM-only-Profil begrenzt; Hybrid-PoC früh, Maximalprofil erst nach Nachweis.

<a id="source-page-16"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  16 -->

## ICD-09 · Projekt, Deployment und Release

Staging und Transfer
teilen sich bei CAL-B die Inhaltsprüfung. Native Images, Bindings und
gruppierte Kalibrierung benötigen Catalog-/Deployment-Kompatibilität
und Resource Admission vor Aktivierung. Siehe [CAL-B](../verification/DR-native-structured-calibration.md#cal-b--complete-dataset-transfer-and-activation).

AR28/29/37 • F: dateibasiert + Manifest, getrennte Bundles, Vollimage-Recovery

```yaml
deployment_id: "sha256:..."
project_id: "<uuid>"
variant_id: "<uuid>"
catalog_hash: "sha256:..."
hardware_profile: "VCLP-P1"
components:
  RT_A: {firmware: "sha256:...", apps: ["sha256:..."]}
  RT_B: {firmware: "sha256:...", apps: ["sha256:..."]}
  Linux: {image: "sha256:...", apps: ["sha256:..."]}
dataset: "sha256:..."
logging: "sha256:..."
resources: "sha256:..."
abi: {major: 1, minor: 0}
```

| Contract | Regel |
| --- | --- |
| Projekt | hardware/, apps/, catalog/, calibration/, logging/, telemetry/, layouts/, deployments/, sessions/. JSON/YAML/CDF/A2L/DBC nach Eignung; SQLite nur rekonstruierbarer Index. Offline editierbar, Git-tauglich. |
| Bundle | Immutable Komponenten + Content-Hashes; Version, target arch/ABI, dependencies, memory, WCET, test report, license/SBOM, git commit, compiler/SDK. Signatur optional später. |
| Deployment | stage → hash validate → compatibility + admission → prepare → activate → verify → committed. Previous-good erhalten; keine Aktivierung gemischter Generationen ohne explizit kompatiblen Übergang. |
| Granularität | Calibration/Logging/Telemetry live nach Admission; einzelne App lokaler Restart; Task-Zuordnung betroffene Runtime; RTOS Neustart nur betroffene MPU; Linux unabhängig. |
| Failure | Stage idempotent, Fortschritt persistent, Status nach Reboot. Bei partieller Aktivierung IN_DOUBT, kompatible Previous-good-Recovery; keine erzwungene globale Atomizität. |
| Release | CI clean checkout, CMake/Cargo, Toolchain lock, unit/SIL/HiL, Artefakt-Hashes, SBOM, Lizenz/NOTICE. Reproduzierbar oder Abweichung dokumentiert. |

APIs: deploy.stage(manifest), upload_chunk(hash,offset,bytes), validate(id), activate(id), verify(id), rollback(id), status(id). Transfer inaktiv, erst nach vollständiger Hashprüfung verfügbar. Linux koordiniert; RT startet letzten lokal gültigen Stand auch ohne Linux. Keine Pflicht zu Cloud/Signing in P1.

G0/G4/G8: inkompatibler ABI, unterbrochener Transfer, fehlerhafter App-Load, Stromausfall beim Commit, unabhängiger Linux-Neustart, Wiederherstellen historischer Version.

<a id="source-page-17"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  17 -->

## ICD-10 · Multimedia, Navigation und Telemetrie

AR10–13 • D: Subsystem-APIs; Kamera-/GNSS-/Funk-Komponenten TBD

| Subsystem / Record | Contract |
| --- | --- |
| CameraFrameRef | camera_id, frame_seq, source_time_ns, exposure start/end, epoch, width/height, format, DMA-BUF handle (lokal), quality. Handle nie ins Wire-Format schreiben. Hardwaretrigger-Zuordnung testen. |
| VideoEncode | 2×1080p60 Ziel; ISP → RGA/VPU/MPP über DMA-BUF. Segment ID, PTS/DTS, frame/source-time Mapping. VBR mit Admission-Obergrenze; Drop Events. |
| AudioBlock | stream_id, sample_seq, source_time_ns, sample_count, sample_rate, channels, format, quality. 48 kHz/24-bit stereo als Budgetmodell; 2 Mikrofone, Lautsprecher. |
| GNSSFix | source_time_ns, UTC validity, lat/lon/alt, velocity, fix type, covariance/accuracy, RTK status, PPS association. ≥20 Hz Ziel; UART-/GNSS-Protokoll abhängig vom Modul. |
| IMUSample | source_time_ns, accel xyz [m/s²], gyro xyz [rad/s], temperature, status, calibration ID, frame ID; 6-DOF, 1 kHz Ziel; Achsenkonvention im Catalog. |
| VisionMeasurement | source_time_ns (Belichtungsbezug), arrival_ns, measurement type, value/covariance, frame IDs, quality. Asynchron zum RT-EKF; delayed measurements explizit behandeln. |
| TelemetrySubscription | TelemetrySubscription: explizite Telemetrieraten, Priorität, max latency/bytes/s, loss policy. Ein Fahrzeugstream zum SysInspect Acquisition Manager, LAN-Multicast an weitere Empfänger. Unabhängig von Logging. |
| Remote Control | Zuverlässiger Control-Kanal; P1 offene Writes nur in isoliertem Netz, keine öffentliche LTE-Exposition. Später optionaler Security-Layer. |

Koordinaten: intern SI, Rechts-Hand-System. D: Vehicle x vorwärts, y links, z oben; Sensor-zu-Fahrzeug-Transform mit Kalibrierungsversion. GNSS global WGS84, lokale ENU-Transformation explizit. Ground Speed CAN/Optical, Slip-Angle und Vehicle Dynamics als User-/Referenz-App, keine fest erzwungene Algorithmik.

APIs: media.configure/start/stop/status; sensor.subscribe; telemetry.configure/status. RT-EKF konsumiert ausschließlich lokale Mirrors, nicht blockierende Linux-RPC. Kamera-/Audio-/Vision-Fehler dürfen RT-Tasks nicht stoppen, Signalqualität/Age sichtbar. Zeitziele ≤100 µs Kamera-Sync und ≤1 ms Video/Measurement sind noch nicht nachgewiesen.

G7: Dual Capture + Encode + Vision/Optical Flow + Audio + Logging + Download; CPU/RAM/VPU/NPU, Frameverlust, End-to-End-Zeit, thermische Dauerlast; reale Sensoren und Treiber erst nach Pinmux-/SDK-Prüfung.

<a id="source-page-18"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  18 -->

## ICD-11 · Zustände, Versorgung und Security

AR15–17/34/35 • F: lokale Automaten, 60 s Backup, Security A zuerst / optional B später

| Zustand / Event | Transition / Verhalten |
| --- | --- |
| OFF → BOOT → SELFTEST | Boot-ID neu, Watchdog/Versorgung, Manifest, RAM und Peripherie prüfen. Fehler → FAULT oder DEGRADED. |
| SELFTEST → READY → RUNNING | Lokale Fähigkeiten verfügbar; start nach konfigurierter Policy. Linux/GNSS nicht Voraussetzung für RT. |
| RUNNING ↔ DEGRADED | Peer/Link/GNSS/SSD/Bus-Off/App-Fehler; betroffene Signals invalid/stale, gesunde Subsysteme weiter. Recovery mit explizitem Rejoin. |
| READY/STOP → UPDATE | Nur erlaubter Update-Zustand; Stage inaktiv, Activate/Verify, ggf. Rollback. Runtime-Calibration separat. |
| POWER_LOST → BACKUP | Abfall erfassen; 60 s Logging/Compute bei ausreichend Energie, Zeitstatus und Batterie überwachen; keine Annahme externer Sensorversorgung. |
| BACKUP → SHUTDOWN → OFF | 60 s plus kontrollierte Finalisierung innerhalb dimensionierter Energie; bei Low-SoC priorisierter Flush, Lücke markieren. RTC-AON bleibt versorgt. |
| FAULT → RECOVERY | Watchdog/Reset-Policy je Fehlerdomäne; nicht automatisch Gesamtsystem neu starten. Lokale A7-Resetgranularität TBD. |

Systemstate = aggregierter Sichtzustand, lokale Automaten autoritativ; Time/Link/Logging/Power als orthogonale Statusfelder. App-Policy bei stale/invalid input muss im Manifest festgelegt werden; keine implizite Weiterfahrtfreigabe. Plattform nicht als funktional sicher qualifiziert.

Diagnostics: diag.read/subscribe/clear mit event_id, node/core/app, source_time, severity, code, count, context. Health: CPU, WCET/Jitter/max, deadlines, Ring high-water, CAN FIFO/drop/bus-off, wire bytes, Clock Drift/uncertainty, SSD, Batterie, Temperatur. Fault injection nur explizit im Testprofil.

Security: P1 SecurityProvider = NONE, isoliertes Vertrauensnetz, keine öffentlich erreichbaren offenen Schreibendpunkte. Stabiler optionaler Provider-Contract authorize(actor, action, resource), transport wrapper (TLS/VPN), verify_bundle(hash/signature), key store; spätere B-Implementierung zuschaltbar und mit eigenen Keys. CRC/Hash und Audit immer aktiv; Audit-Identität in NONE ist unbestätigt. Keine proprietäre Kryptografie; keine Security-Abhängigkeit für RT-Weiterbetrieb. Recovery physisch frei.

TBD: Batterieauslegung, Charger, 8–60 V Transientenschutz, Reset-/Watchdog-Schaltung, Crypto-/Key-Provisioning. G8: Power-Cut, 60 s Logging, RTC-Retention, unabhängiger Reset, Security-Moduswechsel später.

<a id="source-page-19"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  19 -->

## ICD-12 · Engineering, SysInspect und Virtual ECU

Der
[Calibration-Service-Nachtrag](../verification/DR-native-structured-calibration.md#engineering-service-integration)
bindet Online Map Editor, Active Cell, Compare/Merge, Freeze, Undo/Redo,
Rollback und Offline-Historie an autorisierte Backend-Transaktionen.
Admitted Messabos, Capture und Working Views bleiben getrennt.

AR31–33 • F: getrennte Tools, gemeinsamer Core, CLI/API-Parität und native SIL + FMI

| Tool / API | Contract |
| --- | --- |
| FindSys | discover, identify, capabilities, connect; Discovery nur read-only. Reale und virtuelle ECU gleicher logischer Device-Contract. |
| SysAdmin | SysAdmin: Projekt, Deployment, Application Manager, Layout-Measurement, Calibration/Compare/Merge/Branch, Kennfeldeditor und Ressourcenoptimierung. Individuelle bidirektionale Sessions; gemeinsame Library. |
| SysInspect | SysInspect: Live/Offline, Multi-Trace/Multi-Y, Lap/Sector/Distance, Scatter, Histogramm, Statistik, Math, Video, Session Compare, Calibration-/Algorithm-Replay, CSV/MDF4/Python/MATLAB; Acquisition Manager als LAN-Relay. |
| Data Engine | open_session, list_channels, query(channel_ids,time_range, resolution), read_raw, events, dataset_at(time), media_at(time). Lazy Loading, Min/Max Decimation für Anzeige; volle Auflösung für Analyse/Export. |
| CLI / Python | project validate, app build, deploy stage/activate/status, cal apply/rollback, log start/stop/trigger/download, inspect export, sil run; JSON-Ausgabe mit stabilen Errorcodes, kein GUI-Zwang. |
| Virtual ECU | Gleiche Catalog-/SDK-/Dataset-/Control-Semantik; native Host-Binaries, Mock CAN/Ethernet/Clock; deterministische virtuelle Zeit, Seed, Faults und Replay. |
| FMI | FMU Model Exchange/Co-Simulation als Host-Integration, FMI-LS-XCP evaluieren; externe Codegeneratoren akzeptieren, kein eigener Modellierungseditor. |

```bash
vclp project validate --manifest project.yaml --json
vclp app build --target armv7a-rt --profile standard
vclp deploy stage --bundle bundle.json --device RTPlatform
vclp cal apply --dataset track_v13.cdfx --device RTPlatform
vclp sil run --scenario scenarios/can_full.yaml --seed 42
vclp inspect export --session session_0042 --format mf4
```

SIL-Modi: real-time, accelerated, step, replay, fault-injection und Co-Simulation. Simulation verwendet explizite virtuelle Clock; deterministische Reihenfolge bei gleichen Zeitpunkten (node/core/task ID, sequence) oder dokumentierter Scheduler. App-Code gegen Host-SDK neu kompilieren, kein ARM-Binary-Emulationszwang. Replay reproduziert Algorithmus nur mit relevanten Inputs, Initialzustand und Nondeterminismus-Information; ansonsten als Approximation deklarieren.

Abnahme: vollständiger skriptbarer Workflow Build → SIL → Deploy → Calibrate → Record → Replay; identische Dataset-ID, keine unnötigen Duplikate. SIL beweist keine reale WCET- oder Ethernet-Latenz.

<a id="source-page-20"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  20 -->

## ICD-13 · Hardware Interface Contract

AR18/19/36 • F: 2 identische RT-Carrier + separater Linux-Carrier auf Mainboard; P1 SBC/Kabel

| Interface / Grenze | D: logischer Signal-/Funktionsvertrag | TBD vor P2 |
| --- | --- | --- |
| Power in | Mainboard 8–60 V perspektivisch, Backup-Batterie, AON RTC; je Modul geschaltete Versorgung, Power-good, enable, fault. | Rail-Spannungen, Strom, Sequencing, Transienten, Stecker. |
| RT ETH0 / ETH1 | 2×100M Full Duplex je RT: ETH0 direkt A↔B, ETH1 Switch. PHY bevorzugt auf RT-Carrier; MDI-Grenze zum Mainboard als Kandidat. | RMII Pinmux, MDI/Isolation/Termination/Magnetics, PHY und Signalqualität. |
| Linux Ethernet | ETH0 1G Switch-Uplink, ETH1 1G externer Serviceport. 5-Port-Switch mit zwei freien Ports. | RGMII/PHY, MDI-Grenze, Switch/Clock und PTP-Verhalten. |
| CAN | 2 native je RT, 2 SPI optional; Transceiver auf Carrier bevorzugt, CANH/L/GND zum Mainboard. Terminierung konfigurierbar. | Transceiver, 8M-Signalqualität, ESD, Bus-Termination, Schutz. |
| Time | GNSS PPS Fanout; Capture je SoC, RTC-Zugriff redundant möglich, GNSS-Zeitnachrichten. Optional SYNC Master-Ausgang mit Fencing. | I/O-Level, Capture-Pins, RTC-Bus-Arbitration, Pulls, Clock. |
| Management | Reset/Boot straps/Debug UART/JTAG; Module presence, ID/revision/capabilities; Watchdog- und Power-Fault. | Bootsequenz, Resetgranularität, elektrische Pegel, Recovery. |
| Linux Peripherie | NVMe, 2× MIPI CSI, Audio, LTE, WLAN, 868 MHz am Linux-Modul; GNSS/IMU-Zuordnung nach Pinmux. | Sensor-/Radio-SKUs, Treiber, Antennen, Lane-/IRQ-Matrix. |
| Mechanik | Keyed connectors, GND/Shield, passive Kühlung bevorzugt; keine Hot-Plug-Annahme. | Kontaktzahl, Stromrating, Befestigung, Temperatur/EMV/Vibration. |

P1 erst mit Entwicklungsboards und Kabeln die vollständige Parallelbelegung nachweisen. Hardwaremanifest exportiert slots, node IDs, CAN buses, link speeds, timer/IRQ/DMA resources, storage, capabilities. Beide RT-Carrier identisch; Slot-ID bestimmt A/B statt hardcodierter Firmware. Pin-/Rail-/Steckerbelegung nicht aus SoC-Datenblatt allein ableiten.

P2-Freeze-Gate: reale Hersteller-Pinouts + Schaltpläne, Pinmux/Clock/IRQ/DMA-Matrix, G1–G4, Power-/SI-/Thermikreview. Ohne diese Daten wäre eine konkrete Pin-Nummerierung spekulativ.

<a id="source-page-21"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  21 -->

## ICD-14 · Ressourcenmodell und Admission

Der Compiler addiert
Parameterbanken, Index/Metadaten, Prepare-Scratch, begrenzte Lookup-,
Einzelread-, Kopier- und Tracebudgets pro Release sowie Cache-Interferenz
zum Response-Time-Modell. Mandatory Calibration Audit, Checkpoints,
Rotationsanker und optionale D3/D4-Diagnose werden separat von
System Core V1 und der garantierten Nutzsignalreserve dimensioniert.
Die [Startprofile](../verification/DR-native-structured-calibration.md#ownership-scheduling-and-admission)
sind konfigurierbare Host-Vorschläge. Ziel-WCET und der physische
500-µs-Nachweis bleiben erforderlich.

AR07/38 • F: 4 User-Kerne, Lastprofile statt gleichzeitiger unbeschränkter Maxima

Resource manifest pro App/Task und Stream: worst-case period/event rate, WCET, blocking/jitter, RAM/Stack, signals in/out, rates, record types, coherence, placement constraints, CAN-TX budget, source node, deadline. Compiler erzeugt Task-/Signalgraph, Subscription-Tabellen, Queue-/Memory-Layout und nachvollziehbare Rechnung. Bei fehlenden gemessenen WCETs nur experimentelles Deployment, kein Release-Pass.

| Prüfung | Formel / Grenze |
| --- | --- |
| CPU User | Pro Core fixed-priority response-time R_i = C_i+B_i+Σ ceil((R_i+J_h)/T_h)·C_h; R_i ≤ D_i, Eventbursts separat. CPU-Reserve nach Benchmark; Systemdienste nicht auf User-Kernen. |
| System Core | CAN ISR/FIFO/Decode + IPC + Logging + Control + Zeit + Diagnose; unter kombinierten Lasten vermessen. Optional SPI-CAN zuerst begrenzen. |
| CAN | Je Bus tatsächlicher Frame-Mix, Arbitration/Data-Rate, Stuffing, DLC, Fehler/Retry, Burst, TX. 100k Frames/s @8M gesamt nur Modell. |
| RT Ethernet | Wire bits/s je Richtung = 8·Σ(packet rate·(payload+114 B)) bei IPv4/UDP D-Header; ≤35 Mbit/s regulär inkl. PTP/Control. |
| Logging Ethernet | ≤70 Mbit/s je Richtung / RT-Link; tatsächliche Group-/Raw-Records, Retries und Verteilung. 1G-Uplink getrennt. |
| Logging | N ≤32.768 User-Signale; Σ User-Raten ≤2.048.000/s, max. 1.024×2 kHz. Systemkanäle/Eventbursts, Rohdaten und weitere Abos zusätzlich budgetieren. |
| RAM / Storage | Summe statischer Regionen, Queues, working sets, DMA, CMA, Pinning/Pretrigger und Writer-Stalls; tatsächliche nutzbare RAM-Menge statt nomineller Kapazität. |
| SSD | ≥ tatsächlicher Sustained Write + gleichzeitiger Read; Reserve, Endurance, Power-loss und VBR. 64/128 GB initial, 512 GB max. |

Optimizer: erst harte Constraints erfüllen, dann gewichtete Ziele Transferbytes/s, Deadline-Reserve, CPU-/RAM-Lastbalance und Anzahl geänderter Platzierungen minimieren. Manuelle Platzierung P1; später Alternativvorschläge inkl. Vorher/Nachher-Bilanz und betroffener Guarantees. Benutzer bestätigt neuen Plan; kein Live-Migrieren.

Beispiel: 250k FAST32-Updates/s in 100-µs-Batches → 25,12 % RT-Wire-Last je Richtung. Bei 500k → 41,12 % und Reject/Optimierung. 1.024 schnelle Signale gleich verteilt + CAN → ca. 58 % bei vollen Bulk-Paketen; tatsächliche Group-/Burst-Kosten messen.

<a id="source-page-22"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  22 -->

## ICD-14 · Verifikation und Freeze-Gates

Abnahme-Matrix • alle Entwurfsparameter D, sofern nicht explizit als F gekennzeichnet

| Gate / ICD | Messung / Abnahmekriterium |
| --- | --- |
| G0 / 01,09,12 | Greenfield-Repo und Referenztests anlegen; Catalog-ID-/Import-Round-trip; clean build; konkrete SDK/Lib-Versionen und Lizenzen pinnen. |
| G1 / 02,03,13 | Je RK3506 drei RTOS-Instanzen, 4 exklusive User-Kerne; Shared-Memory-Cache/IRQ/DMA, beide MACs, statisch und ladbar. Rust-Referenz-App/ABI-Test. |
| G2 / 05 | Vier native CAN FD, 1/4 Mbit/s BRS DLC8 100 %; 0 Drops und max 500 µs RX-Ende→User-Store lokal und remote. 8M/DLC-Mix/Fehler separat. |
| G3 / 04,06 | RT-IPC unter kombinierter Last, Wire-Rate inkl. Overhead; GNSS-unabhängige Sync, RTC-Kaltstart, Master-Crash/Rejoin/Partition; keine rückwärts laufenden Timestamps. |
| G4 / 02,14 | 4 User-Kerne unter repräsentativer Last mit WCET/Deadline/Jitter; System-Core bleibt separat; Admission Reject und Fault Injection. |
| G5 / 08,14 | 32.768×1 Hz und 1.024×2 kHz, Mischprofile, Trigger, Roh-CAN, MDF4-Round-trip, paralleler Download; Datenlücken explizit; RAM-/Hybridprofile dokumentieren. |
| G6 / 07 | CAL01–27 inkl. Scheduled Apply, Compare/Merge/Migrate, Reconciliation, A2L/XCP-Interop, CDF, History/Rekonstruktion, SIL. |
| G7 / 10 | Dual Video/Audio, Vision/Sensorfusion, Funk und Logging; Timestamp-/Frame-Drop-/Thermiknachweis. |
| G8 / 09,11 | Linux-/RT-Ausfall, unterbrochener Deployment-Commit, SSD Power-Cut/Full, 60 s Power-Off, RTC-AON, Rejoin und Recovery. |
| G9 / 13 | P2 elektrische und mechanische Freigabe, Pinmux, EMV, Temperatur, Vibration. Keine Safety-Zertifizierung impliziert. |

### TBD-Register und Review-Verantwortung

RT/BSP: AMP-Boot/ABI/Loader/IRQ/Cache, CAN-/Timer-/PTP-Hardware. Networking: UDP/TCP-Implementierung, Batch/Queue/Wire-Last und Failover. Data/Tools: XCPlite/CDF/A2L-Mapping, MDF4-Writer/Recovery, Session-Replay und FMI. Hardware: reale P1-SKUs, Pin-/Rail-/Stecker-Matrix, Batterie/EMV/Thermik. System: zulässige Lastkombinationen, Messdauer, Failover-/Skew-Ziel und Security-Optionen. Diese Nachweise vor jeweiligem Freeze abarbeiten.

Prüfprotokoll je Test: Build/Deployment/Catalog Hash, HW-Revision, Zeitreferenz, Stimulus/Frame-Mix, Dauer, Maxima/P50/P99/P99.9, Drop-/Deadline-Zähler, Logdateien und Pass/Fail. Keine rein statistische Garantie für unbekannte Worst Cases. ICD-Datenlayouts und APIs erst nach Review und Referenztests als Rev. 1.0 freigeben.

<a id="source-page-23"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  23 -->

## GA-001 · Client- und Capture-Contract

ICD-07/12/14 • F: strikte Konfigurationsgrenzen, gemeinsame Library; D: API-Entwurf

| API / Objekt | Contract |
| --- | --- |
| layout.open / edit / close | Client-lokale Layoutdaten. Nur measurement.subscribe/update/unsubscribe aufrufen; niemals log.configure oder telemetry.configure implizit ausführen. |
| measurement.subscribe(spec) | Client ID, Layout/Display ID, Signal-IDs, rate/mode, coherence, max_age, delivery; Ergebnis: subscription ID, effective rate, resource report, status. |
| measurement.update / close | Neue Ressourcen vor Austausch zulassen; bei Ablehnung bisherige Subscription unverändert. Close/Disconnect gibt nur eigene Subscription frei. |
| log.configure / telemetry.configure | Separater expliziter Befehl, erwartete Konfigurationsgeneration, Admission, atomare Aktivierung. Layoutänderung hat keine Schreibberechtigung auf diese Objekte. |
| CAPACITY / RATE_OFFER | Wenn keine Reserve: ablehnen oder reduzierte Rate anbieten, erst nach Annahme aktivieren. Vorhandenes zugesagtes Storage-Profil unverändert. User sieht requested/effective und Grund. |
| Capture registry | Auf ECU; Key = Signalgruppe + Source-Event + Sampling-/Zeitsemantik. Mehrere Sinks teilen Capture-Blöcke nur bei identischer Semantik. Kein implizites Umtakten. |
| Engineering Core | In-process Library je Tool. Kein globaler PC-Dienst. SysAdmin individuelle Sessions; SysInspect Acquisition Manager als expliziter LAN-Relay (S. 27). |
| SysInspect UX | Global LOCAL/LIVE (T), Display-Override, getrennte Acquisition/DataBrowser, beweglicher Channel Browser, Graph-Kontext, Drag/drop, Multi-Y, Condition Lights, Properties und Context Menus. |

### Abnahmetests

Unter maximal zugelassenem Logging: Layout öffnen, 2-kHz-Abos anfordern, schließen, Client abstürzen. Loggingtable-/Telemetry-Hash, Storage-Rate, Drops und RT-Deadline unverändert. Rate-Offer oder Reject; gleiche und unterschiedliche Captures, individuelle Control-Sessions und Relay-Ausfall testen. Details S. 27–30.

<a id="source-page-24"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  24 -->

## GA-001 · Logging Control & Pflichtsatz

ICD-08/11 • F: zentrale Trigger-Engine und obligatorische Systeminformationen; D: logischer Vertrag

| Objekt / API | Contract |
| --- | --- |
| SystemLoggingProfile | Versionierter Pflichtsatz aus Kanal-IDs, Periodik, Eventklassen und Metadaten. Effektive Loggingtable = User-Auswahl ∪ Systemprofil, Deduplizierung per ID/Sampling. Keine User-Löschung. |
| TriggerSpec | id, source_kind, source_id, edge/level, debounce, holdoff, condition, action, pre/post, retrigger policy, priority. Alle Triggerquellen nutzen eine Engine. |
| log.command | start/stop/trigger/clear/status; request_id, source, timestamp, expected config generation. Clear nur explizit für ausgewählte abgeschlossene Sessions, nicht aktive Capture-Daten. |
| Trigger sources | Power, App, Parameter, CAN, virtueller Wert, Engineering, Zeit, Fehler, GNSS/Lap, externer CAN-Taster. Source-Timestamp und effektive Aktion erfassen. |
| Logger status | Systemsignale: state, session ID, armed, triggered, pending bytes, dropped, committed, free space, oldest retained timestamp, config generation. |
| Session core events | Initial manifest/dataset, Boot/Reset, Watchdog, Deadline Miss, CAN error/drop, Buffer/SSD, Time Master/Quality, Versorgung, Calibration-/Deployment-Transaktionen. |
| Core periodic channels | CPU/RAM/Queue-High-Water, CAN Load/Errors, Clock Quality, Storage, Batterie/Versorgung, Logging State. D: 1–10 Hz je Health-Gruppe, konkrete Liste/Raten offen. |
| Admission | Obligatorischer Systemkanalsatz und Eventbudget zusätzlich zu 32.768 User-Kanälen bzw. 2,048 MSa/s reservieren; tatsächliche kombinierte Last nachweisen. |

### Abnahme

Leere User-Loggingtable erzeugt gültige Session mit Pflichtsatz. Entfernen eines Pflichtkanals wird abgelehnt/kanonisch ergänzt. Trigger aus mehreren Quellen, Re-Trigger, manueller Stop, 60-s-Power-Off und Recovery unter Last. Manifeste und Calibration-Checkpoints rekonstruierbar. Ein separater persistenter Crash-Kontext ist AR45-Option, nicht freigegebene Pflicht.

<a id="source-page-25"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  25 -->

## GA-001 · Timing, Overrides und State

ICD-01/02/07 • F: Latenz im User-Code abrufbar, Parameter-Override und App-State; D: Schnittstellen

Timing-Metadaten werden im lokalen Store atomar zum Wert publiziert. Bei cross-node-Transfer bleibt Source-Time erhalten; lokale Available-Time wird beim erfolgreichen Publish gesetzt. Das SDK liefert keine erfundene Latenz bei nicht kompatibler Time-Domain oder ungültiger Synchronisation.

```c
// D: Ergänzung per ABI minor; fester Output-Buffer, keine Blockierung.
struct vclp_timing_v1 {
  uint64_t source_ns, available_ns, read_ns;
  uint64_t age_ns, source_to_store_ns, uncertainty_ns;
  uint32_t epoch, generation, valid_mask, reserved;
};
// read_timed(ctx, handle, value_out, timing_out)
// validity bits separate: SOURCE, AVAILABLE, AGE, LATENCY, UNCERTAINTY
// value and timing must describe same publication sequence.
```

| API / Objekt | Contract |
| --- | --- |
| read_timed / read_group | Latest value + kohärente Metadaten; gemeinsame Capture-ID wenn vorhanden. Age bei Read; Latenz Source→Store. Unbekannte Werte über valid_mask, nicht 0. |
| parameter.override | Temporärer, typisierter Overlay mit Scope (App/Group), TTL optional, request_id, bounds/dependencies, expliziter Aktivierung und Release. Active Dataset unverändert; effektiver Parameterwert gesondert sichtbar. Commit nur separate Calibration-Transaktion. |
| signal.source_select | F: Originalquelle und effektiver Wert getrennt; Manual/Generator/Replay/Fault/Simulation mit eindeutiger Source-ID, Quality und Events. Keine zweite globale Signaldefinition. |
| state descriptor | State ID, schema/version, max_bytes, persistent/volatile/replay, restore policy. App serialisiert begrenzten Inhalt, keine rohen Pointer; Init/Restore an definierter Grenze. |
| state.checkpoint / restore | D: versionierter Blob, timestamp, app/dataset/schema hash, sequence/CRC. Asynchron persistieren; RT liest/schreibt begrenzten lokalen Buffer. Restore/Migration explizit validieren. |

Timing-/State-/Override-API ist ein Entwurf, keine fertige C-Header-Freigabe. 65.536 Slots; 4 MiB je 64-B-Vollkopie. Zusätzliche Timing-Metadaten ggf. Storegröße neu budgetieren. Tests: stale/invalid, Unsync, Sequenzkonsistenz, TTL, Commit/Release, Crash/Restore.

<a id="source-page-26"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  26 -->

## GA-001 · Freigegebene Architektur und Nachweise

AR39–48 • Funktionen und Varianten bestätigt; konkrete APIs, Wire-Layouts, Ressourcenwerte und Bibliotheksintegration bleiben zu validieren.

| AR | ICD-Bezug / Designaufgabe |
| --- | --- |
| AR39 | Signal Lifecycle & Stimulation: Override- und Timing-API, Gruppen-/Snapshot-Semantik; Normalbetrieb und Testbetrieb. |
| AR40 | CAN Communication Engine: TX-Deadline, Arbitration, Burst-Last, Loop-Schutz, Sendefreigaben; vier User-Kerne schützen. |
| AR41 | Application State: Checkpoint-Frequenz und RAM/NVM-Budget, atomare Writes, Restore-/Failure-Policy. |
| AR42 | Acquisition: individueller SysAdmin-Control-Pfad, gruppierter Downlink optional, SysInspect-LAN-Multicast, parallele Edits, Lease expiry, Rejoin. Multi-ECU später. |
| AR43 | Engineering UX: T-Hotkey, Channel Browser, Drag/drop, Mehrfach-Y, Condition Lights, Layout-Persistenz, Multi-Monitor. |
| AR44 | Session & Vehicle Management: Track-/Lap-Definition, Richtungs-/Hystereseprüfung, fehlende GNSS-Daten, Export inklusive Hash-Referenzen. |
| AR45 | Diagnostics & Profiling: Per-App Trace, WCET/CPU/Queue/Latency, Debug ohne globalen Halt soweit möglich, Overhead-Budget. |
| AR46 | External Device Integration: Discovery/Capabilities, Timeout/Fault/Units, TX/RX-Budgets; UDS-/XCP-Client Umfang offen. |
| AR47 | Automated Test Framework: Artefakte, Seeds, Fault Injection, Test-Abbruch, HiL-Fixtures und sichere Bench-Sendefreigabe. |
| AR48 | Capacity: 65.536 Signale, 32.768 Parameter, 256 Apps, 1.024 Tasks, 128 Loggingtables, 512 Trigger, 16 Clients; 64 Geräte später. Pflichtsatz zusätzlich; Boundary-Tests. |

### Freeze- und Testregeln

G0/G4/G5/G6/G8 um bestätigte GAP-/AR-Contracts erweitern. CAN TX/Restbus, parallele Clients, SysInspect LAN-Multicast, Session-/Track-Management, Debug/Trace, Geräteprofile, HiL-Runner und Kapazitätsgrenzen testen. Multi-ECU erst nach erfolgreichen Single-ECU-Fahrzeugtests; keine Abnahmevoraussetzung für P1.

<a id="source-page-27"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  27 -->

## AR42 · SysInspect Telemetry Relay

F: ein Fahrzeugstream; D: logischer Transport- und Discovery-Contract, konkrete Wire-Felder vor Freeze testen.

### Datenpfad / Zuständigkeit

ECU telemetry publisher → genau ein aktiver SysInspect Acquisition Manager pro Fahrzeug/Telemetrieprofil → UDP-Multicast im lokalen Streckennetz → SysInspect-Abonnenten. Relay als expliziter Betriebsmodus im Toolprozess, keine zwingende globale Host-Serviceinstanz. Client-Library kann direkt abonnieren. Lokale Storage-Engine, RT-IPC und individuelle SysAdmin-Sessions bleiben getrennt.

D: telemetry.attach(device_id, profile_id, expected_generation) → stream_id, generation, lease, schema_hash, status. ECU/Relay verhindern unbeabsichtigte Doppelstreams; bei Wechsel alte Lease freigeben/ablaufen lassen. Relay stoppt nicht das Logging. telemetry.relay_start(stream_id, interface, group, port) und relay_stop/status als logische APIs. Gruppenadresse/Port konfigurierbar, LAN-Scope/TTL 1 als Startentwurf; keine öffentliche Exposition.

### Framing und Rejoin

D: StreamDescriptor = device_id, boot_id, stream_id, catalog_hash, generation, time_domain, rate_profile, transport_version. Datagramme: stream/generation, sequence, source-time base, record count, length, flags/quality; Payload wiederverwendeter Telemetry-Codec. Keine Veränderung der Quellzeit durch Relay. Sequenzlücken erfassen, UDP-Multicast ohne individuelle Retransmissions; Status für Drop/Reorder/Duplicate. Begrenzte Pakete ohne IP-Fragmentierung anstreben.

D: Descriptor via Discovery/Control oder periodische Announcement; Join erhält Catalog über separaten Read-only-Request/Cache. Nach Relay-/ECU-Wechsel neue Generation, ungültige Samples nicht mischen. Empfänger filtern lokal. LAN-Teilnehmer verändern keine Fahrzeug-Abos; Profilwechsel nur explizit. Optional lokaler Unicast-Fallback bei ungeeignetem LAN, ohne zusätzliche Fahrzeugstreams. IGMP/Switch/WLAN-Verhalten und Relay-Recovery messen.

### Gates

1/2/16 LAN-Empfänger: Fahrzeug-Bytes/s und Telemetrieprofil unverändert; mehrere Empfänger sehen dieselben Sequenzen und Source-Times (Verluste sichtbar). Relay-Ausfall/Rejoin, Catalog-Wechsel, Paketverlust, langsame Empfänger; keine Storage-/RT-Regression. LAN-Multicast nicht als garantiert verlustfreier Kanal behandeln.

<a id="source-page-28"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  28 -->

## AR42 · SysAdmin Sessions und Downlink

F: individuelle Verbindung je Benutzer; D: logische APIs und Zustandsmodell.

### Session und Subscriptions

D: session.open(device_id, client_instance_id, capabilities) → session_id, boot_id, catalog_generation, lease. session.heartbeat / close; Reconnect validiert Generation und erneuert Subscriptions explizit. Pro Client separate Control-Verbindung mit Request-ID, ACK/Error und Session-Zuordnung. Kein globaler PC-Daemon.

measurement.subscribe/update/unsubscribe (S. 23) nur für aktuell benötigte Layoutsignale. D: spec = layout/display ID, channel list, sampling/event, rate, coherence, max_age, delivery; result = subscription ID, effective spec, delivery route, capacity status. Update atomar nach Admission; bei Reject bleibt bisherige Subscription gültig. Kein implizites log.configure/telemetry.configure.

### Gemeinsamer Downlink nur bei passender Semantik

D: CaptureKey = device/node, channel/group, event, time domain, sampling mode/phase, quality/coherence. Capture Registry referenzgezählt. Erfassung/Transfer zu RK3576 und Downlink-Fanout separat optimieren. Individuelle Abos sind Default. Identische Datenströme oder wirtschaftliche Teilgruppen können als gemeinsamer Downlink (z. B. Multicast in geeignetem LAN) ausgegeben werden. GroupDescriptor mit Generation, Mitgliedschaft und eindeutiger Signal-/Rate-Definition.

Keine pauschale Vereinigung aller Layoutdaten an alle Teilnehmer. Individuelle Streams bleiben für unterschiedliche Signale, Events oder Raten möglich; Downsampling nur wenn semantisch zulässig. Keine Commands/ACKs/privaten Edits per Multicast. Group-Join/Leave, Rejoin und Release unabhängig vom individuellen Control-Pfad. Fallback auf Unicast sofern Admission erlaubt.

### Admission und Failure

RT, lokale MDF4-Aufzeichnung inkl. Systemreserve und zugelassene Fahrzeugtelemetrie unverändert. Zusatzabos separat auf Capture-, CPU-, RAM-, internen Link- und externen Downlink-Bedarf prüfen. RATE_OFFER erst nach Bestätigung; REJECT bei fehlender Reserve. Client-Lease-Ablauf entfernt nur dessen Referenzen und temporäre Edit-Leases/Overrides; andere Clients und gespeicherte Config bleiben unverändert. Tests mit disjunkten, teilweise überlappenden und identischen Layouts bei maximalem Logging.

<a id="source-page-29"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  29 -->

## AR42 · Parallele Calibration

F: mehrere Engineers gleichzeitig, keine ECU-weite Sperre. D: objektbezogene Revisionen und optionale Edit-Leases.

### Optimistische Revision + optionale Lease

D: cal.read(param_id) → value, effective_value, object_revision, dataset_generation, quality. cal.edit_begin(param_id or group, expected_revision) → optional lease_id, owner_session, expiry. cal.edit_renew / edit_end. Kurze Lease nur während aktiver Bearbeitung, nicht dauerhaft bei bloßer Auswahl; bei Ablauf/Disconnect freigeben. Reads bleiben immer möglich. Lease-Kollision zeigt Owner/Scope/Expiry; kein erzwungenes globales Lock.

D: cal.apply(tx_id, session_id, edits[{id, expected_revision, value}], dependency_readset, activation_time, lease_ids) → accepted/rejected/conflict, effective_revision, actual_activation per MPU. Unabhängige Änderungen verschiedener Parameter dürfen trotz zwischenzeitlicher Dataset-Generation erfolgreich sein. Revisionsprüfung auf Write- und relevantem Dependency-Readset; zusammenhängende Maps/Curves bzw. abhängige Gruppen atomar. Kein stilles Last-Writer-Wins.

### Commit und Fehlersemantik

Prepare: Grenzen, Abhängigkeiten, Revisionen, Lease, Runtime-Zustand und Ressourcen prüfen. Lokale Snapshot-Aktivierung an Task-Grenze; bei mehreren MPUs vorhandenen Scheduled-Apply-/Reconciliation-Contract (ICD-07) anwenden. Keine atomare Zusage bei Partition. Idempotente tx_id, Timeout/Status-Abfrage, History mit tatsächlichen Aktivierungszeitpunkten. Bei CONFLICT aktuelle Werte/Revisionen zurückmelden, User entscheidet über erneuten Apply.

Live Apply, Parameter-Overlay und persistenter Dataset-Commit bleiben getrennt. Working Copies je Benutzer; Compare/Merge bei Commit. Param-Revisionen auch für native/XCP-Schreiboperationen wirksam; XCP-Integration ggf. Mapping auf Transaktions-/Revisionsebene und Fremdtool-Beschränkungen im PoC prüfen. Actor/Session für Audit, im Security-NONE-Modus nicht verifiziert.

### Abnahme

Engineer A passt PID-Gains an, B überwacht thermische Limits und ändert Pumpensollwerte: beide arbeiten gleichzeitig. Disjunkte Writes erfolgreich, gleiches Objekt konfliktbehaftet, Lease-Timeout/Disconnect, zwei abhängige Writes atomar, partieller Node-Ausfall und Rejoin. Measurement läuft parallel, keine RT- oder Storage-Regression.

<a id="source-page-30"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  30 -->

## AR39–41 · Ergänzende Runtime-Contracts

F: freigegebene Funktionsprinzipien; D: logische API-Entwürfe. Keine freigegebene binäre ABI-Erweiterung.

### Override und Timing

D: override.create(target_id, kind, value/source, scope, priority, owner, validity, activation_time) → override_id/status; override.update/release/status. Gültigkeit: one-task, timed, session, explicit, scheduled, conditional; Neustart deaktiviert standardmäßig. Bounds/Dependencies, gleiche Priorität Konflikt, Original/effective/Source-ID, History. Parameter-Overlay verändert persistentes Dataset nicht.

D: timing_v2 erweitert S. 25 um rx_end_ns/producer_ns und separate Validitätsbits. Physische source_ns unbekannt ohne Sensorzeit; available/read lokal; rx_end→available ≤500 µs im vereinbarten CAN-Profil, source→available nur bei bekannter Quelle und kompatibler Uhr. Atomarer Value+Timing-Read, Gruppen-/Snapshot-Semantik, begrenzte Historie/Resampling ohne blockierendes RPC.

### CAN TX, Gateway und Restbus

D: TxMessageSpec(bus, id, format, codec, mode, period, phase, deadline, missed_release, counter_policy, checksum_hook, max_event_rate, enable); tx.configure/enable/submit_raw/status. Scheduler erfasst release, enqueue, controller handoff und tatsächlichen TX-Zeitpunkt soweit Hardware nachweisbar. Keine garantierte physische TX-Deadline bei fremder Vollauslastung. Bounded Queue, Miss/Drop-Policy, Counter-/Retry-Regel. GatewaySpec mit source/destination, filter, id remap, conversion, condition, rate limit, loop validation. Standardengine System-Core; komplexe Restbusmodelle explizite User-App.

### State und Rollout

D: state.register(id,schema,max_bytes,retention,replay,restore_policy); state.checkpoint(reason)/restore/reset/status. Bounded konsistenter RAM-Snapshot; asynchroner NVM-Commit mit App/Schema/Softwarehash, timestamp, sequence, length, CRC, previous-good. Coldstart/Migration bei Inkompatibilität; koordinierte Checkpoints für Replay. Keine rohen Pointer.

Multi-ECU: erst nach ersten erfolgreichen Single-ECU-Fahrzeugtests. Geräteidentität und Capability-/Catalog-Generation jetzt kapseln; geräteübergreifende Sessions/Time/Deployment/Calibration und 64 Geräte/Projekt später. P1 benötigt nur eine logische ECU mit drei internen MPUs und mehrere Clients.

<a id="source-page-31"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  31 -->

## IR01–03 · Store und RT-IPC

F: Prinzipien bestätigt; D: Speicherlayout, Record-Layout und Batchzeiten vor binärem Freeze reviewen.

| Contract | Entwurfsregel |
| --- | --- |
| Store | Hot Value statisch/kompakt, Timing/Catalog/Override/History separat. Konsistente Publikationssequenz für Value+Timing; kein Netz-/Storage-Wait. 65.536 logische Slots; nur benötigte Mirrors. |
| FAST32 / EXT64 | 8 B / 16 B bleiben D-Layouts S. 8. Nur nutzen, wenn erforderliche Zeit-/Quality-Semantik ohne Informationsverlust abbildbar. |
| TIMED32 (D) | 24 B: u16 slot@0, u8 quality@2, u8 flags@3, u32 value_bits@4, u32 source_delta@8, u32 rx_delta@12, u32 producer_seq@16, u32 uncertainty@20. Delta-Einheit, signed/unsigned, Basis/Overflow, Flags und TIMED64 vor Freeze spezifizieren; keine stillen Defaults. |
| GROUP / EVENT | Capture-ID, Zeitbasis, Schema, Quality, Sequence; Compiler wählt bei identischer Semantik. Kein implizites Resampling. |
| Micro-Batching (D) | Besonders kritisch 0–25 µs, regulär 25–100 µs, Bulk 0,5–5 ms als Startwerte. Bounded Queue, Priorität, MTU und maximale Blockierung pro Stream prüfen. |
| Latency | 500 µs RX-Ende→lokaler/Remote-User-Store. Budgetentwurf 50+40+100+130+50+30+100 µs. Ethernet-Wartezeit und eigene Sendedauer vollständig messen; Reglerkette separat. |

<a id="source-page-32"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  32 -->

## IR04–08 · Validation und Data Engine

D: konkrete Prüffälle und Schnittstellen werden im zugehörigen WP ausgearbeitet; keine fertige Implementierung.

| IR | Contract / Test |
| --- | --- |
| IR04 | Vier native CAN FD 1/4 Mbit/s, DLC8 100 % ohne Drops; kurze Frames, DLC64, Signalanzahl, Gateway/TX, Fehler und aktive User-Workloads gezielt stressen. 8 Mbit/s und SPI separat. Externe Referenz, lokale und Remote-Latenz max. 500 µs im vereinbarten Profil, keine stillen Drops; reale Buslast/Frame-Mix dokumentieren. |
| IR05 | Hybrid-Puffer früh in P1 evaluieren; RAM-only begrenzter Einstieg. 60 s Pre/Post und Power-off, 32.768 User-Kanäle / 2,048 MSa/s plus Systemreserve bleiben. Keine stille Kürzung. 60-s-Fenster bei zugelassenem Profil, Segment-Pinning, Schreibstalls, Power-Cut, Wiederherstellung und Pflichtdaten prüfen. |
| IR06 | Application Descriptor zuerst; statische Host-/ARM-Referenz, C/C++ und Rust früh parallel. ELF-Loader danach; Advanced HAL bleibt möglich. ABI-Layout/Targets, FPU, Lifecycle, bounded Unload, fehlerhafte Apps; Rust- und Loader-PoCs vor Target-Freeze. |
| IR07 | Immutable lokale Snapshots, objektbezogene Revisionen, Dependency-Readset, optionale Edit-Leases; koordinierte Aktivierung und Journal/Reconcile. Alle CAL01–27 Pflicht. Disjunkte Edits parallel, Konflikte sichtbar, Task-Grenze, Partition/Crash und History; keine bedingungslose verteilte Atomizität. |
| IR08 | MDF4 nativ; 4.2 Startkandidat / 4.3 nach Nachweis. mdflib Kandidat, unabhängiger Reader. Keine universelle Formatabstraktion, kein DLG2/Legacy. 32.768×1 Hz und 1.024×2 kHz, Raw CAN, Events, Quality, Checkpoints, Recovery, paralleler Download. |

### MDF4 Writer – logische API (D)

open(session_manifest, group_schema), append_group(immutable_capture), append_event(event), checkpoint(dataset, deployment), flush(), finalize_segment(), status(), recover(path). Bounded queue zwischen Capture und Writer; ownership/lifetime explizit. Kein DLG2/Legacy. Tests prüfen unabhängig lesbare Daten, nicht nur Rückgabewert des Writers.

<a id="source-page-33"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  33 -->

## IR09–13 · Engineering und Release

Gemeinsame Contracts für Host, RT und Linux; Software- und Target-Abnahmen getrennt.

| IR | Contract / Test |
| --- | --- |
| IR09 | Drei logische MPUs, vier User-Kerne, gemeinsame Runtime-Contracts, virtuelle Uhr/Bus/Netz. Referenzfahrzeug mit Dynamics, Traction, Thermal, Energy. FMI statt eigener umfassender Modellsprache. Reproduzierbarer Host-Workflow, Fault Injection und Replay. Kein physischer WCET-Nachweis durch SIL. |
| IR10 | Reale SKU/Pinout, AMP, zwei CAN + zwei MAC je RT, PPS/Timer/Debug/Watchdog und Linux-Peripherie gleichzeitig verifizieren. P2 vorbereiten, nicht einfrieren. G1–G4 plus Pinmux-/Rail-/SI-Freigabe; Fahrzeug-Gate G9 separat. |
| IR11 | Ein VCLP-Repository, unabhängige Build-Targets, explizite Abhängigkeiten und gemeinsame Contracts. CANView vollständig separat. Clean checkout/build, dependency boundaries, gepinnte SDK/Libs und dokumentierte Lizenzen. |
| IR12 | Host/Core/SIL/Engineering und kritische Hardware-PoCs früh parallel. Gemeinsame Schnittstellen; Integration bei M04. Multi-ECU erst nach M07. M01/M02 funktional, M03 real; kein Weiterreichen unbewiesener Timing-Annahmen. |
| IR13 | Fünf Workstreams, 63 geplante WPs, 18 PoCs, M00–M07. Maschinenlesbare WP-Verträge, Abhängigkeiten, Tests und Evidence; agentische Umsetzung mit Review. Traceability, DAG, funktionale und Target-Abnahme getrennt; kein Pass ohne Nachweis. |

### Evidence Contract

Jeder Testreport enthält WP-/Test-ID, Commit, Catalog-/Deployment-Hash, HW-Revision/Backend, Seed, Lastprofil, Messdauer, Maxima/Perzentile, Drops und Status PASS/FAIL/BLOCKED/SKIP. Hardware fehlt: BLOCKED, nicht PASS. MIP-001 Rev. 1.1 referenziert G0–G9; ICD-Entwürfe erst nach Review, Golden Vectors und PoCs einfrieren.

<a id="source-page-34"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  34 -->

## GA-002 · AR49–AR50

F: Funktionen bestätigt; D: konkrete Contract-Felder und API-Namen als Entwurf

### AR49 – User-Code Instrumentation

D: Metadaten-Descriptor mit object_id, source_key, kind, schema, owner, capabilities, provenance und optional naming_profile. Explizite ID oder stabiler versionierter Source-Key; keine Ableitung allein aus Name/Adresse. Code-First-Extraktion und Catalog-First-Codegen in getrennten Build-Stufen; Konflikte mit Typ/Unit/Owner/Capability nicht still überschreiben. Capabilities (measurable, loggable, telemetry, calibratable, override, rx_observable, tx_capable, tx_enabled, replay, persistent, internal) sind funktionale Rechte, keine Authentifizierung. TX enable ist Runtime-/Konfigurationsstatus, nicht statisches Recht. Konkrete Makro- und ABI-Form nach PoC.

Traceability: ICD-01/02/12 · WP1.01, WP1.02, WP1.03, WP1.05, WP4.05

### AR50 – DBC & Communication Management

D: registry entries (dbc_id, content_hash, revision, enabled, bus_id, local_node, overrides); Source-Key (bus, IDE, CAN-ID, Message, Signal/Mux-Kontext). Local-Node-Kandidaten aus BU_, BO_-Transmittern und SG_-Receivern; Mehrdeutigkeit explizit auflösen. TX-State je Message/Mux-Instanz mit Defaults, Request-Revision, immutable Encoded-Snapshot, Queue-Request-ID, bestätigtem TX-Status und optional separat zugeordnetem Feedback. Disjunkte Signal-Patches mergen; Konflikte/Abhängigkeiten prüfen. Counter/CRC erst nach finalem Snapshot gemäß AR40. Routing stage/validate/apply/status/hash; lokale Atomizität, verteilte Fehler gemäß AR35/IR07. Decode-, Raw-Logging-Filter und TX-Freigaben separat; kein Hardwarefilter, der erforderliches Raw Logging verhindert.

Traceability: ICD-01/05/09/12 · WP1.02, WP1.03, WP1.11, WP4.07

<a id="source-page-35"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  35 -->

## GA-002 · AR51–AR52

F: Funktionen bestätigt; D: konkrete Contract-Felder und API-Namen als Entwurf

### AR51 – Signal Conditioning & Fallback

D: pipeline raw → physical conversion → optionale Calibration-Korrektur → Conditioning → Quality/Fallback → Effective Value; Originalwert, Kalibrierrevision, Source-Time und Ersatzwert-Herkunft abrufbar. Ungültige Eingänge nicht als gültige frische Messungen behandeln; Filter-/Fallback-Verhalten bei invalidem Input und Rejoin deklarieren. Producer-Rate, requested/admitted/observed capture rate, fresh-source-rate und Capture-/Source-Time separat; Source-Event versus Latest explizit. Keine Pflicht zu nativen Filtern im RT-Pfad; Ressourcenbudget für aktivierte Verarbeitung.

Traceability: ICD-01/02/07/08 · WP1.04, WP1.12, WP3.02, WP4.05

### AR52 – Capture Consistency

D: publication identity = producer_id + boot/epoch + source_seq + catalog_generation + object_id; immutable Source-Value/Time/Quality. Capture-Key gemäß AR42; Consumer-Metadaten (Capture-Time, Age, Link-GAP, lokale Validität) separat. Dedup nur bei gleicher Capture-Semantik; kein globaler Takt. Seed und Producer-Ereignisindex determinieren synthetische Werte, nie Client-Identität. Kein Einfluss auf reservierte Recording-/Telemetry-Ressourcen.

Traceability: ICD-01/03/04/08/12 · WP1.04, WP3.02, WP3.11, WP5.03

<a id="source-page-36"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  36 -->

## GA-002 · AR53–AR54

F: Funktionen bestätigt; D: konkrete Contract-Felder und API-Namen als Entwurf

### AR53 – Project Synchronization & Device Provisioning

D: target.describe / read_manifest / read_component(hash) / compare / pull / push über individuelle Control-Session. Readback enthält aktive, persistente, staged und previous-good Generationen je verfügbarer Komponente; Source-Referenz und tatsächliche Byte-Verfügbarkeit unterscheiden. Pull erzeugt lokale Kopie/Branch; lokale Änderungen explizit mergen. Vor Writes Schema/Generation/ABI prüfen, veraltete Bindings sperren. Provisioning: discover → identify → network → base image → project → deployment/dataset → selftest → release. Factory Reset explizit bestätigen, Umfang (Identity, Data, Firmware, Network) dokumentieren; Recovery-Pfad erhalten.

Traceability: ICD-07/09/11/12 · WP3.06, WP3.12, WP4.03, WP4.07

### AR54 – Session & Storage Lifecycle

D: Session UUID bleibt Primärschlüssel; persistente per-device Run-Nummer atomar reservieren, Lücken nach Crash erlaubt, niemals wiederverwenden im selben Counter-Epoch. Konfigurierbare Namen ohne Pfad-Traversal, Kollisionsschutz. Transferzustand per Session/Artefakt: MISSING/PARTIAL/VERIFIED/REMOTE_ONLY/LOCAL_ONLY (Darstellung; Zustandsmodell präzisieren). VERIFIED erst bei vollständigem Manifest und allen Pflichtartefakten. Delete/Retention nur abgeschlossene ungeschützte Sessions; laufende/triggergeschützte nicht löschen; atomarer Index-Rebuild. Auto-Delete standardmäßig aus, explizite Retention-Policy, Transfer best effort mit reserviertem Logging-Budget.

Traceability: ICD-08/12 · WP3.05, WP3.09, WP4.08, WP4.09

<a id="source-page-37"></a>

<!-- INTERFACE CONTROL DOCUMENT  /  37 -->

## GA-002 · AR55–AR56

F: Funktionen bestätigt; D: konkrete Contract-Felder und API-Namen als Entwurf

### AR55 – Host Telemetry Recording

D: Acquisition Manager Fan-out aus einem Stream an Live/Multicast/Host-MDF4. Host-Session hat eigene UUID, source device/boot/session ID soweit verfügbar, Catalog/Telemetry-Generation, source time mapping, arrival time optional und Gap-Events. Quelle ONBOARD vs HOST_TELEMETRY, keine stille Rekonstruktion fehlender Samples; unvollständige Metadaten kennzeichnen. Manuell/Auto/Event Start/Stop, lokale Speicher-/Writer-Admission, keine Rückwirkung auf Fahrzeugstream.

Traceability: ICD-08/10/12 · WP3.09, WP3.10, WP4.08, WP4.09

### AR56 – Display Templates & Composite Widgets

D: template_id, revision/hash, slots (Typ/Unit/Capabilities), children, conditions, defaults; instance_id, bindings, overrides. Template-Referenzen azyklisch, gebundene Objekte existieren, Controls benötigen passende Capability. Explizites Update auf neue Template-Revision; Instanz-Overrides erhalten. Aktive Measurement-Bindings inklusive Conditions/Hidden-Policy deduplizieren und per AR42 zulassen; Offline-SysInspect keine Fahrzeug-Abos; Layout niemals Loggingtable/Telemetry ändern.

Traceability: ICD-12 · WP4.04, WP4.05, WP4.10

## Approved supplement · 2026-12-09

ICD-01/02/03/07/08/09/11/14 are supplemented by the approved runtime, publication and logging decisions. ICD-04 transport remains unchanged. See [approval and traceability](../verification/architecture-approval-2026-12-09.md).
