"""Refresh public official FPL inputs; never fabricate Vortex forecasts or episodes."""
import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API = 'https://fantasy.premierleague.com/api'
ROOT = Path(__file__).resolve().parent


def validate(bootstrap, fixtures):
    if not isinstance(bootstrap, dict):
        raise ValueError('Invalid bootstrap response')
    for name in ('elements', 'teams', 'events'):
        rows = bootstrap.get(name)
        if not isinstance(rows, list) or not rows:
            raise ValueError(f'Missing official {name}')
        ids = [row['id'] for row in rows]
        if len(set(ids)) != len(ids):
            raise ValueError(f'Duplicate official {name} IDs')
    teams = {row['id'] for row in bootstrap['teams']}
    if any(p.get('team') not in teams or not p.get('code') or not p.get('web_name')
           for p in bootstrap['elements']):
        raise ValueError('Unresolved official player identity')
    if not isinstance(fixtures, list) or not fixtures:
        raise ValueError('Missing official fixtures')
    ids = [row['id'] for row in fixtures]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate fixture IDs')
    if any(f.get('team_h') not in teams or f.get('team_a') not in teams
           or f['team_h'] == f['team_a'] for f in fixtures):
        raise ValueError('Unresolved fixture teams')


def refresh(destination, session=None):
    owned = session is None
    if owned:
        session = requests.Session()
        session.headers.update({'User-Agent': 'FPL-VORTEX-SHORTS/1.0'})
        session.mount('https://', HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=('GET',), respect_retry_after_header=False)))
    try:
        data, receipts = {}, {}
        for name, endpoint in [('bootstrap', 'bootstrap-static/'), ('fixtures', 'fixtures/')]:
            url = f'{API}/{endpoint}'
            response = session.get(url, timeout=(10, 45))
            response.raise_for_status()
            if float(response.headers.get('Age', '0')) > 86400:
                raise ValueError('Official response cache is older than 24 hours')
            data[name] = response.json()
            receipts[name] = {'url': url, 'sha256': hashlib.sha256(response.content).hexdigest(),
                              'server_date': response.headers.get('Date'),
                              'cache_age_seconds': response.headers.get('Age')}
        validate(data['bootstrap'], data['fixtures'])
        snapshot = {'schema_version': 1, 'source': 'official_fpl_api',
                    'retrieved_at': datetime.now(timezone.utc).isoformat(),
                    'publish_enabled': False, 'receipts': receipts, **data}
        # Install only a complete validated pair, preserving the previous snapshot on failure.
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent,
                                             delete=False) as out:
                temporary = Path(out.name)
                json.dump(snapshot, out, ensure_ascii=False)
                out.flush()
                os.fsync(out.fileno())
            temporary.replace(destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return snapshot
    finally:
        if owned:
            session.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'data/official-fpl.json')
    args = parser.parse_args()
    snapshot = refresh(args.out)
    print(f"Official FPL refreshed: {len(snapshot['bootstrap']['elements'])} players, "
          f"{len(snapshot['fixtures'])} fixtures; no episode or post created")


if __name__ == '__main__':
    main()
