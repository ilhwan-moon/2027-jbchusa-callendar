"""교회 구글 캘린더(공개 iCal) → church/<id>-<year>.json
apps-script/ChurchCalendar.gs 와 같은 모양으로 만들어서, 따로 배포할 서버 없이 GitHub Pages 에서 바로 읽습니다.
GitHub Actions(.github/workflows/church.yml)가 하루 몇 번 돌려서 바뀌었을 때만 올립니다.
사용: python3 scripts/church_ics.py   (pip install icalendar recurring-ical-events)"""
import datetime as dt, json, pathlib, re, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
import icalendar, recurring_ical_events

root = pathlib.Path(__file__).resolve().parent.parent
data = (root / 'data.js').read_text()
YEAR = int(re.search(r'YEAR:\s*(\d{4})', data).group(1))
# data.js CHURCHES 에서 ical 칸이 있는 교회만
CHURCHES = re.findall(r"id:\s*'([\w-]+)'[^}]*?ical:\s*'([^']+)'", data)

def one(cid, cal_id):
    url = 'https://calendar.google.com/calendar/ical/' + urllib.parse.quote(cal_id, safe='') + '/public/basic.ics'
    with urllib.request.urlopen(url, timeout=60) as r:
        cal = icalendar.Calendar.from_ical(r.read())
    if cal.name != 'VCALENDAR' or cal.get('METHOD') == 'CANCEL':
        raise ValueError('Invalid calendar')
    tz = 'America/Los_Angeles' if cid == 'la-corona' else str(cal.get('X-WR-TIMEZONE') or 'America/Los_Angeles')
    # Preserve UTC recurrence slots across DST. Only floating values need the local zone.
    cal.pop('X-WR-TIMEZONE', None)
    zone = ZoneInfo(tz)
    first = dt.datetime(YEAR, 1, 1, tzinfo=zone)
    limit = first.replace(year=YEAR + 1)
    hidden = {str(ev.get('UID')) for ev in cal.walk('VEVENT')
              if 'RECURRENCE-ID' not in ev and not publishable(ev)}
    # 취소된 회차는 DTSTART 없이 원래 시각만 올 수 있다. 전개 전에 회차를 보존한다.
    for event in cal.walk('VEVENT'):
        if 'DTSTART' not in event and 'RECURRENCE-ID' in event and not publishable(event):
            event['DTSTART'] = event['RECURRENCE-ID']
    # Some providers leave subsequent UTC occurrences public after a range override.
    # Check the original slot too, including moved occurrences and floating dates.
    def instant(value):
        if not isinstance(value, dt.datetime):
            value = dt.datetime.combine(value, dt.time())
        if value.tzinfo is None:
            value = value.replace(tzinfo=zone)
        return value.astimezone(dt.timezone.utc)

    blocked_from = {}
    for event in cal.walk('VEVENT'):
        rid = event.get('RECURRENCE-ID')
        if rid is not None and not publishable(event) and str(rid.params.get('RANGE', '')).upper() == 'THISANDFUTURE':
            uid = str(event.get('UID'))
            cutoff = instant(rid.dt)
            blocked_from[uid] = min(cutoff, blocked_from.get(uid, cutoff))
    events = []
    for ev in recurring_ical_events.of(cal).between(first, limit):
        if str(ev.get('UID')) in hidden or not publishable(ev):
            continue
        cutoff = blocked_from.get(str(ev.get('UID')))
        if cutoff is not None and instant(ev.get('RECURRENCE-ID', ev['DTSTART']).dt) >= cutoff:
            continue
        s, e = ev['DTSTART'].dt, ev.get('DTEND').dt if ev.get('DTEND') else None
        all_day = not isinstance(s, dt.datetime)
        if all_day:
            e = e or s + dt.timedelta(days=1)
            st, en = s.isoformat(), e.isoformat()
        else:
            e = e or s
            st = instant(s).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            en = instant(e).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        events.append({'title': str(ev.get('SUMMARY', '')).strip(), 'location': str(ev.get('LOCATION', '')).strip(),
                       'allDay': all_day, 'start': st, 'end': en})
    events.sort(key=lambda x: (x['start'], x['title']))
    save(cid, {'timeZone': tz, 'events': events})


def publishable(ev):
    return (str(ev.get('STATUS', '')).upper() != 'CANCELLED'
            and str(ev.get('CLASS', 'PUBLIC')).upper() == 'PUBLIC')


def save(cid, payload):
    out = root / 'church' / f'{cid}-{YEAR}.json'
    old = json.loads(out.read_text()) if out.exists() else {}
    result = {'church': cid, 'year': YEAR, **payload}
    old.pop('updated', None)
    if old == result:
        return
    out.parent.mkdir(exist_ok=True)
    result['updated'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    out.write_text(json.dumps(result, ensure_ascii=False, indent=0) + '\n')


def sync():
    for cid, cal_id in CHURCHES:
        try:
            one(cid, cal_id)
            print(cid, 'synced')
        except Exception as exc:
            # 비공개 전환 등 조회 실패를 빈 일정으로 오인하거나 이전 공개분을 계속 게시하지 않는다.
            if cid == 'la-corona':
                save(cid, {'error': 'unavailable'})
            reason = getattr(exc, 'code', type(exc).__name__)
            print(f'::warning::{cid} public calendar unavailable ({reason})')


if __name__ == '__main__':
    sync()
