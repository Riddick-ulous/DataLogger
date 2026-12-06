# Host wire codec prototype

The codec implements ICD-04 draft 1.0 header parsing and the FAST32 and EXT
fixed-length records. The caller supplies negotiated peer/session metadata
and the catalog slot type map. Install a matching session and initial
snapshot before ordering packets. The receiver reports missing packets
and rejects duplicates and reordering without advancing its sequence.

Run `python -m unittest discover -s tests/wire` from VCLP. TIMED32/GROUP
remain under review. The reference timing value carries explicit unknown
source time, receive time or uncertainty. This prototype does not implement
bulk records, transport I/O, HELLO negotiation or hardware timing.
