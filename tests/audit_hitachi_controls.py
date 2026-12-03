#!/usr/bin/env python3
"""Passive OpenPort USB trace audit. Never sends a CAN or UDS message."""
import argparse
import json
import re
from pathlib import Path

ROW = re.compile(r'^\s*(\d+) \S+ \S+ (USB_OUT SUBMIT|USB_IN COMPLETE).*?bytes=(\d+)/(\d+) \| (.*?) \|')
TX = re.compile(rb'^att6 (\d+) [^\r\n]*\r\n')
SERVICES = {0x28: 'CommunicationControl', 0x85: 'ControlDTCSetting'}


def controls(path):
    pending, events = {}, []
    errors = 0
    with Path(path).open(encoding='utf-8', errors='strict') as source:
        for line in source:
            if line.startswith('WARNING:') and 'continuity' in line.lower():
                errors += 1
                continue
            match = ROW.match(line)
            if not match:
                continue
            number, direction, count, declared, hex_data = match.groups()
            number, count, declared = int(number), int(count), int(declared)
            if count != declared:
                errors += 1
            if not count:
                continue
            try:
                data = bytes.fromhex(hex_data)
            except ValueError:
                errors += 1
                continue
            if len(data) != count:
                errors += 1
                continue
            if direction in pending:
                expected, header, record, buffer = pending.pop(direction)
                data = buffer + data
            elif direction == 'USB_OUT SUBMIT' and (request := TX.match(data)):
                header, record = request.end(), number
                expected = header + int(request[1])
            elif direction == 'USB_IN COMPLETE' and data.startswith(b'ar6') and len(data) >= 9:
                header, record = 9, number
                expected = 4 + data[3]
            else:
                continue
            if len(data) < expected:
                pending[direction] = (expected, header, record, data)
                continue
            if len(data) != expected or len(data) < header + 4:
                errors += 1
                continue
            if direction == 'USB_IN COMPLETE' and data[4] & 0x90:
                continue  # Transmit/start-of-message notifications, not replies.
            can_id = int.from_bytes(data[header:header+4], 'big')
            payload = data[header+4:]
            if not payload:
                continue
            if direction == 'USB_OUT SUBMIT' and payload[0] in SERVICES:
                events.append((record, 'TX', can_id, payload))
            elif direction == 'USB_IN COMPLETE' and (payload[0] in (0x68, 0xC5) or
                    (payload[0] == 0x7F and len(payload) >= 2 and payload[1] in SERVICES)):
                events.append((record, 'RX', can_id, payload))
    return sorted(events, key=lambda x:x[0]), errors + len(pending)


def audit(events, errors=0):
    requests = {sid: [] for sid in SERVICES}
    unmatched = 0
    malformed = 0
    for number, direction, can_id, payload in events:
        if direction == 'TX':
            sid = payload[0]
            if sid not in SERVICES:
                continue
            if len(payload) != (3 if sid == 0x28 else 2) or not (can_id == 0x7DF or 0x7E0 <= can_id <= 0x7E7):
                malformed += 1
                continue
            sub = payload[1] & 0x7F
            if sid == 0x28:
                kind = 'restrict' if sub in (1, 2, 3) else 'restore' if sub == 0 else 'other'
                # Normal communication only. Other communication types must
                # not be treated as restoring the same state.
                if payload[2] != 1:
                    kind = 'other'
            else:
                kind = 'restrict' if sub == 2 else 'restore' if sub == 1 else 'other'
            requests[sid].append({'record': number, 'target': can_id, 'sub': sub,
                                  'kind': kind, 'suppressed': bool(payload[1] & 0x80),
                                  'positive': set(), 'negative': set(), 'pending': 0})
            continue
        sid = payload[1] if payload[0] == 0x7F and len(payload) >= 2 else payload[0]-0x40
        if sid not in SERVICES:
            continue
        # Associate only with the most recent request of this service. An
        # echo with the wrong subfunction cannot confirm the requested state.
        req = requests[sid][-1] if requests[sid] else None
        if req is None or not 0x7E8 <= can_id <= 0x7EF or (req['target'] != 0x7DF and can_id != req['target']+8):
            unmatched += 1
        elif payload[0] == 0x7F and len(payload) == 3:
            if payload[2] == 0x78:
                req['pending'] += 1
            else:
                req['negative'].add(can_id)
        elif len(payload) == 2 and payload[0] == sid+0x40 and payload[1] == req['sub']:
            req['positive'].add(can_id)
        else:
            unmatched += 1
    summary = {}
    for sid, rows in requests.items():
        restrictions = [x for x in rows if x['kind'] == 'restrict']
        restores = [x for x in rows if x['kind'] == 'restore']
        # Never claim all ECUs restored from a functional request or a
        # missing reply. Explicit positive confirmation of the *same* target
        # is required; any capture error or unsupported transition is unknown.
        ambiguous = any(x['target'] == 0x7DF or x['kind'] == 'other' or
                        not x['positive'] or x['negative'] for x in rows)
        state = 'NOT_OBSERVED' if not rows else 'UNCONFIRMED'
        if restrictions and not ambiguous and not errors and not malformed and not unmatched:
            if all(any(y['target'] == x['target'] and y['record'] > x['record']
                       for y in restores) for x in restrictions):
                state = 'EXPLICIT_RESTORE_OBSERVED'
            else:
                state = 'RESTRICTION_CONFIRMED_RESTORE_NOT_OBSERVED'
        summary[SERVICES[sid]] = {'requests': len(rows), 'restriction_requests': len(restrictions),
            'restore_requests': len(restores), 'positive_requests': sum(bool(x['positive']) for x in rows),
            'negative_requests': sum(bool(x['negative']) for x in rows),
            'functional_requests': sum(x['target'] == 0x7DF for x in rows),
            'suppressed_requests': sum(x['suppressed'] for x in rows), 'state': state}
    return {'services': summary, 'capture_issues': errors, 'malformed': malformed,
            'unmatched_replies': unmatched, 'scope': 'observed diagnostic messages only; not a bus-wide health check'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--mcu', choices=('SH7059','SH72543R','SH72544R'), required=True,
                        help='Declared Hitachi model; not inferred from the trace')
    args = parser.parse_args()
    events, errors = controls(args.log)
    print(json.dumps({'model': args.mcu, **audit(events, errors)}, indent=2))

if __name__ == '__main__':
    main()
