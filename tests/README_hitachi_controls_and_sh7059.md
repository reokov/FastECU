# Hitachi control-service evidence and SH7059 support gates

## Scope

Read-only trace inspection is available for the Hitachi SH7059 / SH72543R /
SH72544R family. Denso SH7059 and all other protocols are unchanged.
TesterPresent and a dedicated bytewise readback Verify mode are excluded
from the revised PR09 scope. Ordinary Read and R17 ROM Compare are retained. This contribution does not transmit
CommunicationControl or ControlDTCSetting, add a new authorization
mechanism, enable SH7059 Read/Write, or introduce a new Recovery Write mode.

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

## SH7059 Hitachi

Two earlier supplied traces establish these observed facts:

- Complete selected image geometry: 0x180000 bytes; 1536 read requests.
  The final observed read request covers the end of the selected range,
  followed by a positive return to the default diagnostic session.
- The observed application programming window starts at 0x8000, not the
  0x6000 start of the SH7254R models. There are 6016 observed page requests
  and 6016 positive page acknowledgements, with positive transfer exit
  and ECU checksum confirmation.
- The traces show the expected standard diagnostic session and access
  service exchanges. They do not prove compatibility of the existing
  SH7254R authorization provider, payload transform or checksum correction.

The SH7059 profile remains offline-only. No catalog row, memory model
dispatch, checksum correction or new hardware permission is added.
No dedicated file comparison utility or Read and Verify mode is retained.
A supplied complete 1.5 MiB SH7059 image independently matched the existing
offline additive BE16 checksum profile and boundary markers. That verifies
one image, not a general correction policy or physical transport support.

Before enabling a new hardware driver, establish the supported factory
access provider without extracting or publishing private authorization
material, the correct transfer/data representation, image integrity
requirements, complete range evidence, physical ECU identity and model
compatibility, and a controlled simulator/native acceptance of failure
paths. Physical programming requires independent bench validation.

The two SH7059 Library traces were available through indexed record/range
queries, but raw-byte materialization was unavailable in this environment.
Counts and boundary records were inspected; a full binary replay of those
two files was not performed. No new physical ECU support is claimed.
