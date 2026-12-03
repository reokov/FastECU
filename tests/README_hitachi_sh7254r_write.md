# Hitachi SH72543R / SH72544R programming response hardening

## Scope and limitations

Follow-up to the Read contribution. Existing normal and OBK programming
requests and image geometry are retained; no new programming/recovery
sequence, Test Write permission, or programming authorization is introduced
by the original SH7254R changes. The separate SH7059 candidate reuses this
transaction under its own model and admission guards.

- Check direct send results where supported; abort on an unconfirmed send.
- Require successful programming session and access for both memory models.
- Validate expected reply source, response prefix and full routine identifier.
- Do not discard the first erase reply. Erase, transfer completion and ECU
  checksum confirmation each send once and wait under a bounded deadline
  (50 s, 16 s and 60 s respectively). These limits need hardware validation.
- Preserve the existing three-attempt page retry policy. A checked-send
  failure now stops it immediately, and a foreign response cannot become
  a successful acknowledgement when the filter deadline expires.
- Ignore close events while the write operation owns the dialog. Explicitly
  confirm use of the existing recovery path when OBK is detected.
- Validate block bounds before access; initialize the timing clock and avoid
  negative remaining-time arithmetic.

A complete negative response to the larger-window probe is still only a
rejection, not independent physical ECU identification. A same-source page
acknowledgement without a documented echoed address cannot prove which page
was acknowledged. Do not equate ECU checksum confirmation with identical
firmware bytes or successful post-restart operation. Independent image
readback is optional through ordinary Read and the existing R17 ROM Compare;
a separate Read and Verify mode is deliberately out of scope. Physical
identity/geometry evidence, separately exposed Recovery Write, remote/Linux
driver status and general SH7059 transport remain open. See the separate
SH7059 candidate notes for experimental support and the identification setting.
The recovery confirmation is not a new Recovery Write mode.

## Conservative page pacing (trace-driven follow-up)

The two operator-supplied SH72544R write traces had 10,144 confirmed pages
each. The mean request-to-ACK times were 12.011 ms and 11.899 ms; the mean
inter-page gaps were 0.898 ms and 6.306 ms, respectively. In the slower
capture all observed in-transfer TesterPresent requests occurred after the
final page ACK, not while waiting for it. No TesterPresent diagnostic reply
was observed within the capture filter. This establishes timing, not causation
or general compatibility of the bootloader with additional requests.

Use a 7 ms minimum settling interval after each confirmed page, including
the last, in both existing Hitachi memory models. The existing pre-read
delay and request/acknowledgement logic remain unchanged. The shared driver
delay uses a monotonic elapsed timer, preserving its event-processing behavior
and avoiding midnight/wall-clock discontinuities. Actual Windows timing can
exceed the minimum.

No new TesterPresent, CommunicationControl, DTC-control, authorization or
programming messages are sent. The existing same-source response handling can
treat unsolicited TesterPresent responses as a failed page attempt and drain
a later legitimate ACK before retrying; two synthetic tests reproduce this
risk. TesterPresent is explicitly excluded from the planned driver changes.
Network-wide communication management requires independent support and
restoration evidence before any live implementation.

The private raw traces, ROM contents and identity/authentication material
are not included. Native and bench validation remain required; pacing has
not been demonstrated to improve physical programming success rates.

## Completion and ignition handling

A successful Write requires the existing positive ECU checksum routine
confirmation. Transfer alone cannot complete the operation. Progress reaches
100% only after checksum confirmation; a path with no programmed blocks
cannot return success. Only after a successful Write does a modal information
dialog instruct the operator to turn the ignition OFF, then press OK.
It offers OK/Cancel (default Cancel). The write dialog remains protected
against close events while the prompt is active. OK records operator
confirmation; Cancel or dismissal records that ignition OFF was not confirmed.
Neither response alters the successful programming result or triggers a
second write. The Finished signal follows the operator response and adapter
release attempt. This is manual confirmation, not automatic ignition
detection or proof of ECU boot. There is no automatic readback, ECU reset,
post-write polling or new programming request.

## Operation window

For Hitachi SH7059, SH72543R and SH72544R the Read window stays modal until
the operator closes it. Read ROM starts the existing read transaction;
Read ident. independently requests ECU ID, VIN, CAL ID, ECU Desc and CVN
using read-only diagnostics in the current session. It does not enter a
programming or security session, or alter the saved image/name. Missing
or invalid optional responses are logged, and remaining queries are
stopped if a pending response remains unresolved or a send is refused.
After a complete Read, the Read ROM button is disabled to preserve the
image; MainWindow's existing raw-save flow runs after manual Close.
Stop cancels active Read/identification without closing the log. During
Write no active-operation close/cancel path is enabled. Success, failure,
or cancellation do not automatically close the window. Release the
acquired adapter after each action and before waiting for manual Close;
a failed release prevents another action in that window. The background
battery timer is stopped for these modules; voltage is sampled once on
successful direct acquisition, before ECU exchange. No ECU flash or
authorization algorithm was changed for this UI revision.

## Validation

From the repository root:

```bash
python3 tests/test_hitachi_sh7254r_reply.py
python3 tests/test_hitachi_sh7254r_read.py
python3 tests/test_hitachi_sh7254r_completion.py
python3 tests/test_hitachi_sh7254r_write.py
python3 tests/test_hitachi_sh7254r_finish.py
python3 tests/test_hitachi_transport_open.py
python3 tests/test_hitachi_operation_window.py
```

Local GCC 14.2.0, warnings as errors and UBSan (including float-cast-overflow
for the programming test):
- 25 reply/wait assertions and 35 read transaction scenarios PASS
  (including different CAL IDs and partial/missing/invalid identification).
- 13 completion assertions and 44 production programming/close-guard
  scenarios PASS (including full synthetic SH7059 page transfer and
  single-attempt failures).
- 33 completion-dialog/result-propagation scenarios PASS, including
  SH7059 image and target admission, configurable mismatch handling and
  CAL ID unavailable with valid ECU ID.
- 8 transport acquisition/send regressions and 17 operation-window /
  read-only identification scenarios PASS. These cover nonclosing action
  completion, partial identities, unresolved pending, reentrancy, Stop,
  preservation of a complete ROM, release failure, and manual Close.
- Total: 175/175 assertions/scenarios PASS on extracted production methods
  with synthetic Qt/transport doubles. The profile/document adapter suite
  was updated for the new candidate but not run against a complete native
  checkout in this environment.

The tests use extracted production methods and deterministic Qt/transport
doubles; they do not compile the complete application, exercise native GUI
or adapter ownership, real authentication, actual encryption or ECU flash.
The synthetic write test invokes no hardware. The common page retry test
also checks the default retry behavior when the optional hook is absent.

## Acceptance before merge

1. Native build, UI and existing R17 regression tests.
2. Controlled simulator: rejected session/access/window, immediate and
   delayed erase response, pending, foreign and incomplete acknowledgements,
   send failure, timeout, full routine echo and close guard. Measure actual
   ACK-to-next-request intervals; confirm the 7 ms minimum and absence of
   newly injected services. Confirm the modal ignition prompt is shown only
   after a positive checksum result, never after failed programming; check
   OK, Cancel, progress and absence of automatic retry. Check Read ROM /
   Read ident. / Stop / Close in the native window; confirm the log remains
   visible after success/failure, transport is released before Close, and
   the complete raw image is saved once after Close.
3. Review exact device reply formats and measured timing from authorized
   hardware traces, including the 2 MiB compatibility probe and the
   existing OBK path. Confirm no unintended requests on failures.
4. Only after independent hardware compatibility evidence and appropriate
   bench safeguards, validate programming, firmware readback and boot.
   No physical ECU write or recovery success is claimed here.
