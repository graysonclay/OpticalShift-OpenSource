"""The spools a plate is planned for: one per channel, each a hex colour and a TD.

Tool t prints from slot t + 1 and has a fixed role: 0 cyan, 1 magenta, 2 yellow, 3 black, 4 white. The planner relies
on those roles (black under the caps and on the base, the yellow front strip), so a set is any five spools that fill
them. Planning needs the hex and TD alone. Users never print anything to calibrate.

A spool file is JSON:
  {"name": "My set",
   "cyan":    {"name": "Blue", "hex": "#3A9AD9", "td": 8.0},
   "magenta": {...}, "yellow": {...}, "black": {...}, "white": {...}}
"""
import json
import re
from pathlib import Path

CHANNELS = ('cyan', 'magenta', 'yellow', 'black', 'white')
TD_RANGE = (0.05, 20.)
DEFAULT = Path(__file__).resolve().parent.parent / 'spools' / 'example-5slot.json'   # placeholder values


def check(s):
    """A validated copy of a spool set (hex upper-cased), or SystemExit naming what is wrong."""
    if not isinstance(s, dict):
        raise SystemExit('a spool set is a JSON object with cyan, magenta, yellow, black and white')
    missing = [c for c in CHANNELS if c not in s]
    if missing:
        raise SystemExit(f"the spool set has no {', '.join(missing)}: OpticalShift needs all five channels "
                         '(black lies under every cap and on the base; white is one of the wall and cap colours)')
    out = {'name': str(s.get('name') or 'Custom set')}
    for c in CHANNELS:
        sp = s[c]
        if not isinstance(sp, dict):
            raise SystemExit(f'{c}: must be an object with hex and td')
        hx = str(sp.get('hex', '')).strip()
        if not re.fullmatch(r'#?[0-9A-Fa-f]{6}', hx):
            raise SystemExit(f'{c}: hex must look like #RRGGBB, not {hx!r}')
        try:
            td = float(sp.get('td'))
        except (TypeError, ValueError):
            raise SystemExit(f"{c}: td must be a number, not {sp.get('td')!r}") from None
        if not TD_RANGE[0] <= td <= TD_RANGE[1]:
            raise SystemExit(f'{c}: td {td} is outside {TD_RANGE[0]}-{TD_RANGE[1]}')
        out[c] = {'name': str(sp.get('name') or c.capitalize()), 'hex': '#' + hx.lstrip('#').upper(), 'td': td}
    return out


def load(path=None):
    """The set in a spool file, or the example set when path is None."""
    return check(json.loads(Path(path or DEFAULT).read_text(encoding='utf-8')))


def filaments(s):
    """The set as an optics request's `filaments`: [{name, hex, td}] in slot order (see OPTICS.md)."""
    return [dict(s[c]) for c in CHANNELS]


def names(s):
    """{tool: slot name} for the 3MF and the build report."""
    return {t: s[c]['name'] for t, c in enumerate(CHANNELS)}


def colours(s):
    return [s[c]['hex'] for c in CHANNELS]


def labels(s):
    return [f"{s[c]['name']} {s[c]['hex']} TD {s[c]['td']:g}" for c in CHANNELS]
