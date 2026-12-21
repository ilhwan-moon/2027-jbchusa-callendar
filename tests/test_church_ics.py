import io
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from scripts import church_ics as sync


def feed(*events):
    rows = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'X-WR-TIMEZONE:America/Los_Angeles']
    for uid, fields in events:
        rows.extend(['BEGIN:VEVENT', 'UID:' + uid, 'SUMMARY:' + uid, *fields, 'END:VEVENT'])
    return io.BytesIO(('\r\n'.join(rows + ['END:VCALENDAR', ''])).encode())


class CalendarTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        root = patch.object(sync, 'root', self.root)
        root.start()
        self.addCleanup(root.stop)

    def read(self, cid='la-corona'):
        return json.loads((self.root / 'church' / f'{cid}-2027.json').read_text())

    def convert(self, *events):
        with patch('urllib.request.urlopen', return_value=feed(*events)) as fetch:
            sync.one('la-corona', dict(sync.CHURCHES)['la-corona'])
            fetch.assert_called_once_with(
                'https://calendar.google.com/calendar/ical/jbchcorona%40gmail.com/public/basic.ics', timeout=60)
        return self.read()['events']

    def test_public_only(self):
        fields = ['DTSTART;VALUE=DATE:20270102', 'DTEND;VALUE=DATE:20270104']
        events = self.convert(('open', fields + ['DESCRIPTION:omit', 'ATTENDEE:mailto:omit@example.invalid']),
                              ('hidden', fields + ['CLASS:PRIVATE']),
                              ('secret', fields + ['CLASS:CONFIDENTIAL']),
                              ('cancelled', fields + ['STATUS:CANCELLED']))
        self.assertEqual(events, [dict(title='open', location='', allDay=True, start='2027-01-02', end='2027-01-04')])

    def test_recurrence_exceptions_and_dst(self):
        zone = ';TZID=America/Los_Angeles:202703'
        events = self.convert(
            ('weekly', ['DTSTART' + zone + '07T100000', 'RRULE:FREQ=WEEKLY;COUNT=5',
                        'EXDATE' + zone + '21T100000']),
            ('weekly', ['RECURRENCE-ID' + zone + '28T100000', 'DTSTART' + zone + '28T100000', 'CLASS:PRIVATE']),
            ('weekly', ['RECURRENCE-ID:20270404T170000Z', 'STATUS:CANCELLED']))
        self.assertEqual([e['start'] for e in events], ['2027-03-07T18:00:00.000Z', '2027-03-14T17:00:00.000Z'])

    def test_local_year(self):
        events = self.convert(('prior', ['DTSTART:20270101T073000Z']),
                              ('last', ['DTSTART:20280101T073000Z']),
                              ('next', ['DTSTART:20280101T080000Z']),
                              ('floating', ['DTSTART:20270101T010000']),
                              ('day', ['DTSTART;VALUE=DATE:20270101']))
        self.assertEqual([e['title'] for e in events], ['day', 'floating', 'last'])
        self.assertEqual(events[1]['start'], '2027-01-01T09:00:00.000Z')

    def test_failure_isolated_and_recovery(self):
        self.assertEqual([cid for cid, _ in sync.CHURCHES], ['la-central', 'la-corona'])
        self.convert(('old', ['DTSTART;VALUE=DATE:20270101']))
        with patch('builtins.print'), patch('urllib.request.urlopen', side_effect=[
            feed(('existing', ['DTSTART;VALUE=DATE:20270101'])), PermissionError(), TimeoutError(), feed()
        ]):
            sync.sync()
            self.assertEqual(self.read('la-central')['events'][0]['title'], 'existing')
            self.assertEqual(self.read()['error'], 'unavailable')
            self.assertNotIn('events', self.read())
            sync.sync()
            self.assertEqual(self.read()['events'], [])
            self.assertNotIn('error', self.read())
            self.assertEqual(self.read('la-central')['events'][0]['title'], 'existing')

    def test_hidden_range_never_reappears(self):
        for reason in ['CLASS:PRIVATE', 'CLASS:CONFIDENTIAL', 'STATUS:CANCELLED']:
            with self.subTest(reason=reason):
                events = self.convert(
                    ('weekly', ['DTSTART:20270201T120000Z', 'RRULE:FREQ=WEEKLY;COUNT=4']),
                    ('weekly', ['RECURRENCE-ID;RANGE=THISANDFUTURE:20270208T120000Z',
                                'DTSTART:20270208T120000Z', reason]),
                    ('other', ['DTSTART:20270215T120000Z']))
                self.assertEqual([e['title'] for e in events], ['weekly', 'other'])

    def test_utc_remains_utc_across_dst(self):
        events = self.convert(
            ('weekly', ['DTSTART:20270312T120000Z', 'RRULE:FREQ=WEEKLY;COUNT=4']),
            ('weekly', ['RECURRENCE-ID;RANGE=THISANDFUTURE:20270319T120000Z', 'CLASS:PRIVATE']),
            ('open', ['DTSTART:20270312T130000Z', 'RRULE:FREQ=WEEKLY;COUNT=2']))
        self.assertEqual([e['start'] for e in events], [
            '2027-03-12T12:00:00.000Z', '2027-03-12T13:00:00.000Z', '2027-03-19T13:00:00.000Z'])
