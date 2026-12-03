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
- 13 completion assertions and 28 production programming/close-guard
  scenarios PASS.

The tests use extracted production methods and deterministic Qt/transport
doubles; they do not compile the complete application, exercise native GUI
or adapter ownership, real authentication, actual encryption or ECU flash.
The synthetic write test invokes no hardware. The common page retry test
also checks the default retry behavior when the optional hook is absent.

## Acceptance before merge

1. Native build, UI and existing R17 regression tests.
2. Controlled simulator: rejected session/access/window, immediate and
   delayed erase response, pending, foreign and incomplete acknowledgements,
   send failure, timeout, full routine echo and close guard.
3. Review exact device reply formats and measured timing from authorized
   hardware traces, including the 2 MiB compatibility probe and the
   existing OBK path. Confirm no unintended requests on failures.
4. Only after independent hardware compatibility evidence and appropriate
   bench safeguards, validate programming, firmware readback and boot.
   No physical ECU write or recovery success is claimed here.
