# Hitachi SH72543R / SH72544R programming response hardening

## Scope and limitations

Follow-up to the Read contribution. Existing normal and OBK programming
requests and image geometry are retained; no new programming/recovery
sequence, Test Write permission, SH7059 support, or programming authorization
is introduced.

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
readback, physical identity/geometry evidence, separately exposed Recovery
Write, remote/Linux driver status and new SH7059 transport remain open.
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
risk. A concurrent keep-alive is not justified by these captures. Network-wide
communication management and additional keep-alive behavior require
independent support and restoration evidence before any implementation.

The private raw traces, ROM contents and identity/authentication material
are not included. Native and bench validation remain required; pacing has
not been demonstrated to improve physical programming success rates.

## Validation

From the repository root:

```bash
python3 tests/test_hitachi_sh7254r_reply.py
python3 tests/test_hitachi_sh7254r_read.py
python3 tests/test_hitachi_sh7254r_completion.py
python3 tests/test_hitachi_sh7254r_write.py
```

Local GCC 14.2.0, warnings as errors and UBSan (including float-cast-overflow
for the programming test):
- 25 reply/wait assertions and 20 read transaction scenarios PASS.
- 13 completion assertions and 33 production programming/close-guard
  scenarios PASS (including five new pacing/TesterPresent scenarios).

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
   newly injected services.
3. Review exact device reply formats and measured timing from authorized
   hardware traces, including the 2 MiB compatibility probe and the
   existing OBK path. Confirm no unintended requests on failures.
4. Only after independent hardware compatibility evidence and appropriate
   bench safeguards, validate programming, firmware readback and boot.
   No physical ECU write or recovery success is claimed here.
