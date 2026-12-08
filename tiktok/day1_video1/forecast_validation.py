"""Validation shared by forecast acquisition and offline consumption."""
from datetime import datetime, timedelta

def instant(value, field):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.utcoffset() is None:
            raise ValueError()
        return stamp
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError(f'{field}: missing or invalid timezone-aware timestamp') from error

def recent(value, now, field, hours=24):
    stamp = instant(value, field)
    if not timedelta(0) <= now-stamp <= timedelta(hours=hours):
        raise ValueError(f'{field} is stale or future-dated: {stamp.isoformat()} (checked {now.isoformat()})')

def validate_model(model, now, gameweek, deadline, season=None):
    if model.get('targetGw') != gameweek:
        raise ValueError(f'forecast.targetGw: expected {gameweek}')
    stamp = instant(model.get('deadlineAt'), 'forecast.deadlineAt')
    if stamp <= now or (deadline is not None and stamp != instant(deadline, 'official.deadline_time')):
        raise ValueError('forecast.deadlineAt: passed or does not match the upcoming official deadline')
    if season and model.get('season') != season:
        raise ValueError('forecast.season does not match the selected season')
    for key in ('computedAt','retrievedAt'):
        recent(model.get(key), now, 'forecast.' + key)
