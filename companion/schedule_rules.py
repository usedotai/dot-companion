"""Calendar recurrence and missed-run rules without replaying failed actions."""
from datetime import datetime, timedelta, timezone
import json
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def validate(recurrence=None, catch_up='run_once', grace_seconds=300):
    if catch_up not in {'run_once', 'skip'}:
        raise ValueError('Catch-up must be run_once or skip')
    if type(grace_seconds) not in {int, float} or not math.isfinite(grace_seconds) or not 0 <= grace_seconds <= 86400:
        raise ValueError('Catch-up grace must be between 0 and 86400 seconds')
    result = {'catch_up': catch_up, 'grace_seconds': grace_seconds, 'recurrence': None}
    if recurrence is None:
        return result
    if not isinstance(recurrence, dict) or set(recurrence) - {'frequency', 'timezone', 'time', 'weekdays'}:
        raise ValueError('Use frequency, timezone, time and optional weekdays')
    if recurrence.get('frequency') not in {'daily', 'weekly'}:
        raise ValueError('Calendar frequency must be daily or weekly')
    zone = recurrence.get('timezone')
    try:
        if not isinstance(zone, str) or not zone or len(zone) > 100:
            raise ValueError('Choose an IANA timezone')
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError('Choose an available IANA timezone') from None
    clock = recurrence.get('time')
    if not isinstance(clock, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', clock):
        raise ValueError('Use local time in HH:MM format')
    days = recurrence.get('weekdays', list(range(7)))
    if not isinstance(days, list) or not days or len(days) > 7 or any(type(day) is not int or day not in range(7) for day in days):
        raise ValueError('Weekdays use 0 for Monday through 6 for Sunday')
    if recurrence['frequency'] == 'weekly' and 'weekdays' not in recurrence:
        raise ValueError('Choose weekdays for weekly recurrence')
    result['recurrence'] = {'frequency': recurrence['frequency'], 'timezone': zone, 'time': clock,
                            'weekdays': sorted(set(days)) if recurrence['frequency'] == 'weekly' else list(range(7))}
    return result


def next_calendar(recurrence, after):
    rule = validate(recurrence)['recurrence']
    zone = ZoneInfo(rule['timezone'])
    start = datetime.fromtimestamp(after, timezone.utc).astimezone(zone).date()
    hour, minute = map(int, rule['time'].split(':'))
    for offset in range(370):
        date = start + timedelta(days=offset)
        if date.weekday() not in rule['weekdays']:
            continue
        local = datetime(date.year, date.month, date.day, hour, minute, tzinfo=zone, fold=0)
        instant = local.timestamp()
        restored = datetime.fromtimestamp(instant, zone)
        # Skip nonexistent spring-forward times. Fall-back times fire only at fold 0.
        if restored.replace(tzinfo=None) != local.replace(tzinfo=None) or restored.fold != 0:
            continue
        if instant > after:
            return instant
    raise ValueError('No calendar occurrence found within one year')


def save(store, ident, policy):
    normalized = validate(policy.get('recurrence'), policy.get('catch_up', 'run_once'), policy.get('grace_seconds', 300))
    store.run('INSERT OR REPLACE INTO kv VALUES(?,?)', ('schedule-policy:' + ident, json.dumps(normalized)))
    return normalized


def load(store, ident):
    row = store.one('SELECT value FROM kv WHERE key=?', ('schedule-policy:' + ident,))
    return json.loads(row['value']) if row else validate()


def describe(store, job):
    skipped = store.one("SELECT data FROM events WHERE kind='schedule.skipped' AND json_extract(data,'$.id')=? ORDER BY seq DESC LIMIT 1", (job['id'],))
    return {**job, **load(store, job['id']), 'last_skip': json.loads(skipped['data']) if skipped else None}


def advance(job, policy, now):
    if policy.get('recurrence'):
        return True, next_calendar(policy['recurrence'], now)
    interval = job.get('interval', 0)
    if interval:
        return True, job['due'] + (math.floor((now - job['due']) / interval) + 1) * interval
    return False, job['due']


def decision(store, job, now):
    """Return run, skip or wait. Failed occurrences themselves are never retried."""
    policy = load(store, job['id'])
    active = store.one("SELECT t.id FROM schedule_runs r JOIN tasks t ON t.id=r.task WHERE r.schedule=? AND t.status IN ('queued','running','paused','waiting') LIMIT 1", (job['id'],))
    if active:
        return {'action': 'wait', 'reason': 'Previous run is still active', 'policy': policy}
    recent = store.rows('SELECT t.status,t.finished,t.created FROM schedule_runs r JOIN tasks t ON t.id=r.task WHERE r.schedule=? ORDER BY r.created DESC LIMIT 8', (job['id'],))
    failures = 0
    for row in recent:
        if row['status'] != 'failed':
            break
        failures += 1
    if failures:
        until = (recent[0]['finished'] or recent[0]['created']) + min(3600, 60 * 2 ** (failures - 1))
        if now < until:
            return {'action': 'wait', 'reason': 'Schedule failure cooldown', 'retry_after': until, 'policy': policy}
    if policy['catch_up'] == 'skip' and now - job['due'] > policy['grace_seconds']:
        return {'action': 'skip', 'reason': 'Missed occurrence outside catch-up grace', 'policy': policy}
    return {'action': 'run', 'policy': policy}
