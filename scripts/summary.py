"""Turn raw runs into output voltage, regulation, limits and comparisons. Shared by the summary, the viewer and the report."""
import json
import sys
from pathlib import Path

import numpy as np


def interp(r, t, f):
    """Value of f(log entry) at time t, or at the end of the run"""
    L = r['log']
    return float(f(L[-1])) if t is None else float(np.interp(t, [l['t'] for l in L], [f(l) for l in L]))


class Results:
    def __init__(s, data):
        s.cfg = c = data['config']
        s.runs = data['runs']
        s.R = {(r['case'], r['I']): r for r in s.runs}
        s.cases = [k for k in (c.get('cases') or [dict(name='base', label='Base case')]) if any(r['case'] == k['name'] for r in s.runs)]
        s.src, s.rated = c['source_v'], float(c.get('rated_load', max(c['loads'])))
        dev = [e['device'] for e in c.get('path', []) if 'device' in e]
        s.hot = c.get('watch') or next((d for d in dev if c['devices'][d]['type'] == 'mosfet'), dev[0] if dev else None) or next(iter(s.runs[0]['log'][-1]['Tj']), None)
        s.rest, s.rest_note = s._rest()

    def _rest(s):
        """Resistance outside the board (source, wires, connectors): given, or worked out from one measured output voltage"""
        c = s.cfg
        if 'rest_mohm' in c:
            return c['rest_mohm'] * 1e-3, 'given'
        k = c.get('calibrate')
        if not k:
            return 0., 'not included: output is at the board, not at the load'
        r = s.R.get((k['case'], float(k['load'])))
        if r is None:
            raise ValueError(f'calibrate needs case {k["case"]} at {k["load"]} A among the runs')
        v = (s.src - k['vout'] - interp(r, k.get('t'), lambda l: l['Vboard'])) / r['I']
        if v < 0:
            raise ValueError(f'calibrate: the board alone drops more than the measured {s.src - k["vout"]:.3f} V. Check the copper, device and measurement before going on')
        return v, f'worked out from the measured {k["vout"]:g} V at {k["load"]:g} A ({s.label(k["case"])}), so that reading is not an independent check'

    def label(s, name):
        k = next((k for k in s.cases if k['name'] == name), {})
        return k.get('label', name)

    def vout(s, r, t=None):
        return s.src - r['I'] * s.rest - interp(r, t, lambda l: l['Vboard'])

    def reg(s, r, t=None):
        return 100 * (s.src - s.vout(r, t)) / s.src

    def tj(s, r, t=None, ref=None):
        ref = ref or s.hot
        return interp(r, t, lambda l: l['Tj'].get(ref, l['Tmax']))

    def fate(s, r, ref=None):
        if r['tlimit'] is not None:
            if r['over'] == (ref or s.hot):
                return f'passes {s.cfg["devices"][r["over"]]["tj_max"]:g} °C in {r["tlimit"]:.0f} s'
            return f'{s.tj(r, ref=ref):.0f} °C when {r["over"]} reaches its limit'
        return f'{s.tj(r, ref=ref):.0f} °C' + ('' if r['settled'] else ' (still rising)')

    def others(s):
        """Devices besides the watched one that have a temperature limit"""
        return [d for d, v in s.cfg.get('devices', {}).items() if d != s.hot and v.get('tj_max') and d in s.runs[0]['log'][-1]['Tj']]

    def by_load(s):
        """Regulation of every case at every load, with the ones over the tightest limit marked"""
        q = min(s.cfg.get('limits', {}).get('regulation_pct', []) or [1e9])
        f = lambda r: f'{s.reg(r):.2f} %' + (' (over)' if s.reg(r) > q else '')
        return ['Load'] + [s.label(k['name']) for k in s.cases], [[f'{i:g} A'] + [f(s.R[k['name'], i]) if (k['name'], i) in s.R else 'not run' for k in s.cases] for i in sorted({i for _, i in s.R})]

    def loads(s, case):
        return sorted(I for c, I in s.R if c == case)

    def cross(s, case, limit, dp=2):
        """Load at which end-of-run regulation reaches a limit, in words. It is only read between loads that were run"""
        L = s.loads(case)
        y = [s.reg(s.R[case, I]) for I in L]
        if y[-1] < limit:
            return f'over {L[-1]:g} A'
        if y[0] >= limit:
            return f'under {L[0]:g} A'
        return f'{np.interp(limit, y, L):.{dp}f} A'

    def measured(s):
        """Rows: what, measured, simulated, note"""
        out = []
        for m in s.cfg.get('measured', []):
            r = s.R.get((m['case'], float(m['load'])))
            if r is None:
                continue
            ts = [None] if m.get('t', 'settled') == 'settled' else list(np.atleast_1d(m['t']))
            when = 'settled' if ts == [None] else ' to '.join(f'{t:g}' for t in ts) + ' s'
            k = s.cfg.get('calibrate', {})
            for q, u, f, d in (('vout', 'V', s.vout, 3), ('temp', '°C', lambda r, t: s.tj(r, t, m.get('ref')), 0)):
                if q in m:
                    v = [f(r, t) for t in ts]
                    fit = q == 'vout' and k.get('case') == m['case'] and float(k.get('load', -1)) == float(m['load']) and abs(k['vout'] - m[q]) < 1e-9
                    lo, hi = min(v), max(v)
                    e = 0 if lo <= m[q] <= hi else min((x - m[q] for x in v), key=abs)
                    note = 'used to set the outside resistance, so not a check' if fit else 'inside the simulated range' if e == 0 and len(v) > 1 else f'simulation reads {"high" if e > 0 else "low"} by {abs(e):.{d}f} {u}' if round(abs(e), d) else 'matches'
                    out.append([f'{s.label(m["case"])}, {m["load"]:g} A, {when}: ' + ('output' if q == 'vout' else f'{m.get("ref") or s.hot} temperature'), f'{m[q]:.{d}f} {u}', ' to '.join(dict.fromkeys(f'{x:.{d}f}' for x in v)) + f' {u}', note])
        return out

    def table(s, case):
        """One row per load"""
        rows = []
        for I in s.loads(case):
            r = s.R[case, I]
            l = r['log'][-1]
            rows.append([f'{I:g} A', f'{s.vout(r):.3f} V', f'{s.reg(r):.2f} %', f'{l["V"].get(s.hot, 0) * 1e3:.0f} mV', f'{l["P"].get(s.hot, 0):.2f} W', f'{sum(l["Pcu"]):.3f} W', s.fate(r)] + [s.fate(r, d) for d in s.others()])
        return ['Load', 'Output', 'Regulation', f'{s.hot} drop', f'{s.hot} heat', 'Copper heat', f'{s.hot} temperature'] + [f'{d} temperature' for d in s.others()], rows

    def drops(s, case, I, t=None):
        """Where the volts go: [part of the path, mV]"""
        r, out, k = s.R[case, I], [], 0
        for e in s.cfg.get('path', []):
            if 'device' in e:
                out.append([e['device'], interp(r, t, lambda l: l['V'][e['device']]) * 1e3])
            else:
                out.append([r['segments'][k], interp(r, t, lambda l, k=k: l['R'][k]) * I * e.get('share', 1.) * 1e3])
                k += 1
        if s.rest:
            out.append(['Outside the board (source, wires, connectors)', I * s.rest * 1e3])
        return out

    def balance(s):
        """Worst mismatch between heat in and heat out of the settled runs with real heating, in percent"""
        return max([abs(r['Qin'] - r['Qout']) / r['Qin'] * 100 for r in s.runs if r['settled'] and r['Qin'] > .05] or [float('nan')])


def md(head, rows):
    return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(map(str, r)) + ' |' for r in rows])


def markdown(data):
    R = Results(data)
    lim = R.cfg.get('limits', {}).get('regulation_pct', [])
    o = [f'# {R.cfg.get("title", "Board")}: simulation summary', '', f'Source held at {R.src:g} V, room {R.cfg.get("ambient", 25):g} °C. Outside resistance {R.rest * 1e3:.2f} mΩ ({R.rest_note}).',
         f'Worst heat balance error of settled runs: {R.balance():.2f} %.' + (f' COARSE MESH x{data["coarse"]:g}: not for final numbers.' if data.get('coarse', 1) > 1.01 else '')]
    for c in R.cases:
        h, rows = R.table(c['name'])
        o += ['', f'## {R.label(c["name"])} ({c["name"]})', '', md(h, rows)]
        for q in lim:
            o.append(('\n' if q == lim[0] else '') + f'- Highest load within {q:g} %: {R.cross(c["name"], q)}')
    c0 = R.cases[0]['name']
    I = R.rated if (c0, R.rated) in R.R else R.loads(c0)[-1]
    o += ['', f'## Where the voltage goes, {R.label(c0)} at {I:g} A, end of run', '', md(['Part of the path', 'Drop'], [[a, f'{b:.1f} mV'] for a, b in R.drops(c0, I)])]
    if R.measured():
        o += ['', '## Against measurement', '', md(['Reading', 'Measured', 'Simulated', 'Result'], R.measured())]
    r = R.R[c0, I]
    if r.get('peak'):
        o += ['', f'## Copper at {I:g} A, {R.label(c0)}', '', md(['Copper', 'Highest density (corner value, depends on the mesh)', 'Where', 'Hottest copper'], [[n, f'{p["J"]:.0f} A/mm²', f'{p["layer"]} {p["at"]}', f'{p["Tmax"]:.0f} °C'] for n, p in zip(r['segments'], r['peak'])])]
    o += ['', '## Hottest point of each part', '', md(['Part', 'Temperature'], [[k, f'{v:.0f} °C'] for k, v in sorted(r['parts'].items(), key=lambda q: -q[1])])]
    return '\n'.join(o) + '\n'


if __name__ == '__main__':
    d = json.loads((Path(sys.argv[1]) / 'results.json').read_text(encoding='utf8'))
    t = markdown(d)
    (Path(sys.argv[1]) / 'summary.md').write_text(t, encoding='utf8')
    sys.stdout.reconfigure(encoding='utf8')
    print(t)
