"""Original FPL-FDR display/ranking helpers, copied from the verified source.
Commit cadfa87600bff1cf1292d19e14a3b10415c0e39e
render.py blob 69420dfbec5705631ec91fd593321da53ab1221c; views.py blob ec73c697a746fc0ac6da0aaf4628f2c11c64ebbc; style.css blob 946ca9f60a80e8b1d598cfcc36ef7b3a89d9fc40.
No team goal, CS or FDR estimates recomputed.
"""
from statistics import mean
from decimal import Decimal, ROUND_HALF_DOWN
def eligible(rows: list[dict], kind: str) -> list[dict]:
    """Full-season ranking uses remaining fixtures, never changes past results."""
    return [r for r in rows if not r.get('finished',False)] if kind=='season' else rows

def aggregate(rows: list[dict], weeks: list[int], mode: str = "overall") -> dict:
    """Average FDR/CS per fixture, goals per gameweek including real blank zeros."""
    return {"fdr": mean(r[mode + "_fdr"] for r in rows) if rows else None,
            "goals": sum(r["projected_goals"] for r in rows) / len(weeks),
            "cs": mean(r["cs_probability"] for r in rows) if rows else None}


def rating(row: dict, mode: str) -> float | None:
    """Official ratings may be missing; do not silently substitute VORTEX."""
    return row.get('official_fdr') if mode == 'official' else row.get(mode + '_fdr')


def ordered_teams(payload: dict, weeks: list[int], kind: str, mode: str = 'overall') -> list[dict]:
    """Sort on remaining fixtures for the season map; blanks remain undefined."""
    def key(team):
        values = [rating(r,mode) for r in eligible(payload['rows'],kind) if r['team_id']==team['id'] and (kind=='season' or r['gameweek'] in weeks) and rating(r,mode) is not None]
        if kind in ('cs','goals'):
            rows = [r for r in payload['rows'] if r['team_id']==team['id'] and r['gameweek'] in weeks]
            score = mean(r['cs_probability' if kind=='cs' else 'projected_goals'] for r in rows) if rows else 0
            return (not rows, -score, team['name'])
        return (not values, mean(values) if values else 0, team['name'])
    return sorted(payload['teams'], key=key)


def rounded_metric(metric, value):
    """Display precision first; exact halfway values round to the lower number."""
    if value is None:
        return None
    d = Decimal(str(value))
    if metric == 'cs':
        return (d * 100).quantize(Decimal('1'), rounding=ROUND_HALF_DOWN)
    return d.quantize(Decimal('.1' if metric == 'fdr' else '.01'), rounding=ROUND_HALF_DOWN)


def metric_band(metric, value):
    v = rounded_metric(metric, value)
    if v is None:
        return 'unknown'
    if metric == 'fdr':
        return 'green' if v <= Decimal('2.6') else 'cyan' if v <= Decimal('3.5') else 'grey' if v <= Decimal('4.0') else 'red'
    if metric == 'goals':
        # The specified 1.01–1.09 gap stays in the lower numerical grey band.
        return 'green' if v > Decimal('1.50') else 'cyan' if v >= Decimal('1.10') else 'grey' if v >= Decimal('.61') else 'red'
    if metric == 'cs':
        return 'green' if v > 40 else 'cyan' if v >= 29 else 'grey' if v >= 16 else 'red'
    raise ValueError(metric)


def metric_text(metric, value):
    v = rounded_metric(metric, value)
    return '—' if v is None else str(v) + ('%' if metric == 'cs' else '')

PALETTE = {
  "canvas": "#051126",
  "panel": "#101f32",
  "ink": "#f3f8ff",
  "muted": "#e1efff",
  "line": "#355470",
  "accent": "#60eaff",
  "green": "#47df81",
  "cyan": "#61d9f1",
  "grey": "#d8dee9",
  "red": "#da265c",
  "unknown": "#8796a8"
}
