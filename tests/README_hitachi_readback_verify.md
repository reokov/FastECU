# Independent Hitachi readback verification

## Native workflow (SH72543R / SH72544R)

Start the existing Read operation and choose **Read and Verify** in the
connection confirmation dialog. Select the complete, exact reference BIN
before diagnostic initialization. Cancelling the selection, an unreadable
file or a wrong reference size cancels the operation. Ordinary Read remains
available through OK.

The reference must contain the exact intended programmed bytes, including
any checksum correction performed before Write. Save that corrected BIN
explicitly; an uncorrected original may legitimately differ.

The existing read-only transaction acquires a fresh complete image and
attempts normal session cleanup. Comparison is performed on raw readback
before the R17 document/save processing. Neither the reference nor the
readback is corrected or changed by the comparison. A mismatch does not
discard a successfully acquired raw image. An incomplete/cancelled read
cannot produce a match result.

| Result | Meaning |
| --- | --- |
| FULL_MATCH | Every byte of the selected complete range matches. |
| APPLICATION_MATCH_ONLY | Every byte of the programming window matches; bytes outside it differ. This is not a full match. |
| APPLICATION_MISMATCH | At least one byte in the programming window differs. |
| INVALID | Unsupported geometry, invalid input or comparison not established. |

A mismatch reports the number of differing bytes and the first relevant
offset, not firmware contents. Successful comparison does not establish
physical ECU identity, physical capacity, or post-programming application
startup. Cleanup failure remains an independent warning.

## Offline verification (including Hitachi SH7059)

From the repository root, using an available GCC toolchain:

```bash
g++ -std=c++11 -O2 tests/verify_hitachi_readback.cpp -o verify_hitachi_readback
./verify_hitachi_readback SH7059 reference.bin readback.bin
```

The same comparison helper supports three explicitly selected image
geometries. These are comparison profiles only:

| Model | Complete bytes | Application window start |
| --- | ---: | ---: |
| SH7059 Hitachi | 0x180000 | 0x8000 |
| SH72543R | 0x200000 | 0x6000 |
| SH72544R | 0x280000 | 0x6000 |

Exit codes: 0 full match; 1 application mismatch; 2 invalid input; 3
application-only match. This program opens files read-only, sends no ECU
requests, and does not authorize or implement SH7059 hardware operations.

## Validation

```bash
python3 tests/test_hitachi_sh7254r_read.py
python3 tests/test_hitachi_readback_verify.py
python3 tests/test_hitachi_readback_cli.py
```

GCC 14.2.0 with warnings as errors and UBSan: 34 extracted production Read
scenarios (14 new comparison scenarios), 32 comparison assertions and 17
CLI scenarios PASS. Synthetic images include both complete supported
driver ranges, the offline SH7059 geometry, first/last-byte differences,
wrong sizes, excluded-window differences, cancellation, and cleanup
failure. The native Qt dialog and physical readback remain untested.

Native acceptance: verify the additional button, reference cancellation
and invalid file handling, normal Read regression, raw readback preservation,
all four comparison outcomes and cleanup warning on a controlled simulator.
Only compare physical readbacks from a known supported ECU using the
approved diagnostic procedure. No extra programming, reset or authorization
commands are introduced.
