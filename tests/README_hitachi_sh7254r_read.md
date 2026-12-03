# Hitachi SH72543R / SH72544R read hardening

## Scope

Read-only diagnostic access for the existing SH72543R (2 MiB) and SH72544R
(2.5 MiB) driver. Preserve the existing factory authentication and page request
format. Normal Read no longer performs the programming/OBK probe. The
existing write/recovery paths, checksum algorithms and catalog permissions are
not expanded by this PR.

- Require a positive diagnostic-session reply and authenticated access before
  reading pages. Check source CAN ID, full expected response prefix and exact
  page length; wait for matching Response Pending without resending the request.
- Use checked direct send when available; the legacy Linux and remote paths
  cannot establish driver-level delivery and report that limitation.
- Preserve the original image until every page in the selected range is
  collected. On cancellation or failure, discard incomplete data and attempt
  to return to the default diagnostic session. If a complete read's cleanup
  cannot be confirmed, retain the exact bytes with an explicit warning.
- The selected memory model is checked, but the physical ECU flash size is not
  independently proven. Do not equate selected-range success with detected
  physical size.

## Configuring timeouts

Environment variables read once when starting a Hitachi Read:

| Variable | Default | Accepted values |
| --- | ---: | ---: |
| FASTECU_HITACHI_READ_TIMEOUT_MS | 2000 | 100–30000 |
| FASTECU_HITACHI_PENDING_TIMEOUT_MS | 10000 | 1000–60000 |

Invalid values retain the defaults. Response Pending starts one additional
bounded wait; repeated pending responses cannot restart that budget. These
settings affect this driver's Read only, not Write or other protocols.

## Offline validation

Run from the repository root:

```bash
python3 tests/test_hitachi_sh7254r_reply.py
python3 tests/test_hitachi_sh7254r_read.py
```

The tests compile the production response helper and extracted production
read methods with deterministic C++/Qt/transport doubles, using
`-Wall -Wextra -Werror` and UBSan. No real ECU, real key calculation,
native Qt GUI or J2534 adapter is used.

Validated during development: 25 response/wait assertions and 20 read
transaction scenarios, including both complete image sizes with byte-for-byte
comparison; cancellation, refused send, rejected session and authentication,
short/long/wrong responses, pending, foreign frames and cleanup failure.
Native build and physical ECU tests remain pending.

## Required native acceptance

1. Build on Windows with the standard deployment script, and run the existing
   native UI tests and R17 regression checks.
2. On a controlled diagnostic simulator, check valid, absent, malformed and
   delayed replies, cancellation and session cleanup. Confirm Read does not
   send a programming/download/erase/write request.
3. On a known, authorized healthy ECU of each supported size, verify the read
   against a trusted image, and check diagnostic session exit. No writing is
   needed for this read-only acceptance.
4. Do not enable SH7059, new programming modes or recovery until supported by
   independent protocol and hardware evidence.
