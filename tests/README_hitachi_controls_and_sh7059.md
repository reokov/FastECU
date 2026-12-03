# Hitachi control-service evidence and SH7059 support gates

## Scope

Read-only trace inspection is available for the Hitachi SH7059 / SH72543R /
SH72544R family. Denso SH7059 and all other protocols are unchanged.
TesterPresent and a dedicated bytewise readback Verify mode are excluded
from the revised PR09 scope. Ordinary Read and R17 ROM Compare are retained. This contribution does not transmit
CommunicationControl or ControlDTCSetting, add a new authorization
mechanism, or introduce a new Recovery Write mode. The later SH7059
candidate is a separate integration contribution.

## CommunicationControl / ControlDTCSetting

Run the passive OpenPort USB trace inspector with Python 3.8 or later:

```bash
python3 tests/audit_hitachi_controls.py --mcu SH72544R capture.log
python3 tests/test_hitachi_controls_audit.py
```

The inspector reconstructs relevant fragmented USB messages, separates
adapter notifications from diagnostic responses and counts observed
restriction/restore requests and acknowledgements. It reports uncertainty
for functional-addressed requests, incomplete/negative/wrong responses,
unsupported communication type, and capture continuity warnings. A return
to the default session is not counted as evidence of restoration. Even an
explicit restore observed for a physical target is not a bus-wide health
check. The declared model is not detected by the inspector.

Two supplied successful SH72544R captures and the later SH7059 SE-style
capture were inspected:

| Capture | CommunicationControl requests | DTC control requests | Positive control confirmations | Explicit restoration requests |
| --- | ---: | ---: | ---: | ---: |
| Standard | 0 | 0 | 0 | 0 |
| SH72544R SE-style | 1 | 1 | 0 | 0 |
| SH7059 SE-style | 1 | 1 | 0 | 0 |

The SE-style capture used functional addressing and has a continuity
warning; the original reception filter also limits observation of other
responders. The state of other modules cannot be established. Actual
vehicle-wide restriction of normal communication or diagnostic recording
is not added. In the later SH7059 application log both control requests
were followed by an approximately three-second no-response warning before
programming continued. The successful checksum result does not establish
whether either control changed or restored the state of any module.
The existing conservative page pacing remains unchanged.

Ten synthetic audit tests pass. No raw capture, private firmware data,
ECU identification payload or authentication material is included.

## SH7059 Hitachi — experimental candidate

The complete November 28 read trace was inspected: 1,536 read requests,
1,536 complete 1,024-byte responses, 1,572,864 image bytes, zero observed
gaps/parse errors, and positive default-session cleanup. The trace has a
continuity warning. The reconstructed image and supplied reference both
match the existing checksum profile (0x5AA5); six image bytes differ.

The existing, unchanged standard access implementation matched both
observed access exchanges in the read and December 3 write traces
(an independent arithmetic comparison, not live authorization). The
existing payload transformation reproduced 6,012/6,016 complete pages
against the supplied reference image; four pages differ, so the exact
source image used for that write is not established. No private firmware,
raw trace or authorization material is bundled.

The candidate uses its own SH7059_HITACHI model and catalog entry, normal
identified factory access only, the existing read/write transaction, the
observed geometry, and the original checksum routine. There is no fixed
CAL ID in the protocol, driver or image-admission policy. Available evidence
is limited to the captured calibration; other calibrations are unverified.
Before Write the linked document must have correct identity, size, layout
and already-valid checksum. No new checksum correction algorithm is added.
At least one of the two existing identification queries (CAL ID and ECU ID)
must return a valid identifier; an absent or invalid reply to either
individual query is not fatal. No valid identifier means no programming.
Edit > Settings > Programming > Hitachi SH7059 provides the persistent
"Require matching ECU and ROM CAL IDs before Write" checkbox (default on).
If both CAL IDs are available, a mismatch blocks Write when checked, and
is logged as a warning when unchecked. If ECU CAL ID is unavailable but a
valid ECU ID was received, log that comparison was not possible and
continue the normal admission process. This does not establish hardware
compatibility; the other checks are unchanged. No OBK
recovery probe, new authorization provider, automatic bytewise Verify,
TesterPresent or network-control service is added. A missing or ambiguous
page ACK stops SH7059 Write without resending; the existing SH7254R retry
policy is unchanged.

This is an experimental bench candidate, not validated production support.
Native build and simulator acceptance, an independent successful hardware
Read and backup, verified exact intended reference image, known compatible
isolated bench target and recovery provision are required before physical
Write. The operator prompt is not a hardware safety interlock. ECU checksum
confirmation does not prove subsequent ECU startup. Do not select Denso
SH7059d or either SH7254R model for this target.
