#!/usr/bin/env python3
"""Synthetic passive control evidence tests. No adapter or ECU."""
import unittest
import tempfile
from pathlib import Path
from audit_hitachi_controls import audit, controls


def event(record, direction, can_id, hex_data):
    return (record, direction, can_id, bytes.fromhex(hex_data))


def state(events, service='CommunicationControl', errors=0):
    return audit(events, errors)['services'][service]['state']


class TestAudit(unittest.TestCase):
    def test_absence(self):
        self.assertEqual(state([]), 'NOT_OBSERVED')

    def test_unconfirmed_functional(self):
        events = [event(1,'TX',0x7DF,'28 03 01'),event(2,'RX',0x7E8,'68 03'),
                  event(3,'TX',0x7DF,'28 00 01'),event(4,'RX',0x7E8,'68 00')]
        self.assertEqual(state(events), 'UNCONFIRMED')

    def test_confirmed_physical_restore(self):
        events = [event(1,'TX',0x7E0,'28 03 01'),event(2,'RX',0x7E8,'68 03'),
                  event(3,'TX',0x7E0,'28 00 01'),event(4,'RX',0x7E8,'68 00')]
        self.assertEqual(state(events), 'EXPLICIT_RESTORE_OBSERVED')
        self.assertEqual(state(events[:2]), 'RESTRICTION_CONFIRMED_RESTORE_NOT_OBSERVED')
        self.assertEqual(state(events,errors=1), 'UNCONFIRMED')
        self.assertEqual(state(events[:3]), 'UNCONFIRMED')

    def test_dtc(self):
        events = [event(1,'TX',0x7E0,'85 02'),event(2,'RX',0x7E8,'C5 02'),
                  event(3,'TX',0x7E0,'85 01'),event(4,'RX',0x7E8,'C5 01')]
        self.assertEqual(state(events,'ControlDTCSetting'), 'EXPLICIT_RESTORE_OBSERVED')

    def test_wrong_responder_or_echo(self):
        for can, reply in [(0x7E9,'68 03'),(0x7E8,'68 00'),(0x7E8,'68'),(0x7E8,'7F 28 78')]:
            self.assertEqual(state([event(1,'TX',0x7E0,'28 03 01'),event(2,'RX',can,reply)]), 'UNCONFIRMED')

    def test_negative_and_suppressed(self):
        self.assertEqual(state([event(1,'TX',0x7E0,'28 03 01'),event(2,'RX',0x7E8,'7F 28 22')]), 'UNCONFIRMED')
        self.assertEqual(state([event(1,'TX',0x7E0,'28 83 01')]), 'UNCONFIRMED')

    def test_other_communication_type(self):
        events = [event(1,'TX',0x7E0,'28 03 01'),event(2,'RX',0x7E8,'68 03'),
                  event(3,'TX',0x7E0,'28 00 02'),event(4,'RX',0x7E8,'68 00')]
        self.assertEqual(state(events), 'UNCONFIRMED')

    def test_later_restriction(self):
        events = [event(1,'TX',0x7E0,'28 03 01'),event(2,'RX',0x7E8,'68 03'),
                  event(3,'TX',0x7E0,'28 00 01'),event(4,'RX',0x7E8,'68 00'),
                  event(5,'TX',0x7E0,'28 03 01'),event(6,'RX',0x7E8,'68 03')]
        self.assertEqual(state(events), 'RESTRICTION_CONFIRMED_RESTORE_NOT_OBSERVED')

    def test_continuity_warning(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'trace.log'
            path.write_text('WARNING: Capture continuity cannot be guaranteed.\n')
            events, issues = controls(path)
            self.assertEqual(events, [])
            self.assertEqual(issues, 1)

    def test_fragmented_capture(self):
        def line(n, direction, data):
            return f'{n:06} 2026-01-01 12:00:00.000000 {direction} bytes={len(data)}/{len(data)} | {data.hex(" ").upper()} | \n'
        tx = b'att6 7 64\r\n' + bytes.fromhex('000007e0280301')
        rx = b'ar6' + bytes.fromhex('0b4000000000000007e86803')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'trace.log'
            path.write_text(line(1,'USB_OUT SUBMIT',tx[:13])+line(2,'USB_OUT SUBMIT',tx[13:])+
                            line(3,'USB_IN COMPLETE',rx[:10])+line(4,'USB_IN COMPLETE',rx[10:]))
            events, errors = controls(path)
            self.assertEqual(errors,0)
            self.assertEqual(len(events),2)
            self.assertEqual(state(events), 'RESTRICTION_CONFIRMED_RESTORE_NOT_OBSERVED')

if __name__ == '__main__':
    unittest.main()
