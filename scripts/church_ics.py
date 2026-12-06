"""교회 구글 캘린더(공개 iCal) → church/<id>-<year>.json
apps-script/ChurchCalendar.gs 와 같은 모양으로 만들어서, 따로 배포할 서버 없이 GitHub Pages 에서 바로 읽습니다.
GitHub Actions(.github/workflows/church.yml)가 하루 몇 번 돌려서 바뀌었을 때만 올립니다.
사용: python3 scripts/church_ics.py   (pip install icalendar recurring-ical-events)"""
import datetime as dt, json, pathlib, re, urllib.parse, urllib.request
import icalendar, recurring_ical_events

root = pathlib.Path(__file__).resolve().parent.parent
data = (root / 'data.js').read_text()
YEAR = int(re.search(r'YEAR:\s*(\d{4})', data).group(1))
# data.js CHURCHES 에서 ical 칸이 있는 교회만
CHURCHES = re.findall(r"id:\s*'([\w-]+)'[^}]*?ical:\s*'([^']+)'", data)

def one(cid, cal_id):
    url = 'https://calendar.google.com/calendar/ical/' + urllib.parse.quote(cal_id) + '/public/basic.ics'
    with urllib.request.urlopen(url, timeout=60) as r:
        cal = icalendar.Calendar.from_ical(r.read())
    tz = str(cal.get('X-WR-TIMEZONE') or 'America/Los_Angeles')
    events = []
    for ev in recurring_ical_events.of(cal).between(dt.date(YEAR, 1, 1), dt.date(YEAR + 1, 1, 1)):
        if str(ev.get('STATUS', '')).upper() == 'CANCELLED' or str(ev.get('CLASS', 'PUBLIC')).upper() != 'PUBLIC':
            continue
        s, e = ev['DTSTART'].dt, ev.get('DTEND').dt if ev.get('DTEND') else None
        all_day = not isinstance(s, dt.datetime)
        if all_day:
            e = e or s + dt.timedelta(days=1)
            st, en = s.isoformat(), e.isoformat()
        else:
            e = e or s
            st = s.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            en = e.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        events.append({'title': str(ev.get('SUMMARY', '')).strip(), 'location': str(ev.get('LOCATION', '')).strip(),
                       'allDay': all_day, 'start': st, 'end': en})
    events.sort(key=lambda x: (x['start'], x['title']))
    out = root / 'church' / f'{cid}-{YEAR}.json'
    old = json.loads(out.read_text()) if out.exists() else {}
    if old.get('events') == events:
        print(cid, 'no change', len(events)); return
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'church': cid, 'year': YEAR, 'timeZone': tz,
        'updated': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'events': events}, ensure_ascii=False, indent=0) + '\n')
    print(cid, 'updated', len(events))

for cid, cal_id in CHURCHES:
    one(cid, cal_id)
