"""Build the interactive 3D page (one self-contained HTML file) from the results.

  python make_viewer.py OUT page.html
  python make_viewer.py OUT page.html --shots DIR     also save pictures of the rated load for the report (needs Edge or Chrome)
"""
import argparse
import base64
import html
import json
import os
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

import numpy as np

from board import Board
from summary import Results

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
esc = html.escape


def ticks(lo, hi, n=5):
    raw = (hi - lo) / n
    e = 10 ** np.floor(np.log10(raw))
    st = next(k * e for k in (1, 2, 2.5, 5, 10) if k * e >= raw * .999)
    return [round(float(v), 6) for v in np.arange(np.ceil(lo / st - 1e-6) * st, hi + st * 1e-6, st)]


def charts(R):
    """Output and settled temperature against load for up to three cases, and temperature over time for the first case"""
    cs = [c for c in R.cases if len(R.loads(c['name'])) > 1]
    pick = R.cfg.get('chart_cases')
    cs = [c for c in cs if not pick or c['name'] in pick][:3]
    out, col = [], ['--s1', '--s2', '--s3']
    if cs:
        xm = max(R.loads(c['name'])[-1] for c in cs) * 1.06
        V = {c['name']: [[I, round(R.vout(R.R[c['name'], I]), 4)] for I in R.loads(c['name'])] for c in cs}
        pts = [dict(x=m['load'], y=m['vout']) for m in R.cfg.get('measured', []) if 'vout' in m]
        lim = R.cfg.get('limits', {}).get('regulation_pct', [])
        lo = min([p[1] for v in V.values() for p in v] + [p['y'] for p in pts] + [R.src * (1 - q / 100) for q in lim])
        pad = (R.src - lo) * .08 + 1e-3
        yt = ticks(lo - pad, R.src + pad)
        # labels of two limits that lie close together would overlap: name the tighter one
        out.append(dict(title='Output voltage against load', sub='End of each run' + ('. Diamonds are measurements' if pts else ''), al='Output voltage against load', x=[0, xm], y=[lo - pad, R.src + pad], xt=ticks(0, xm), yt=yt, xl='Load current (A)', xu='A', u='V', dp=3,
                        ref=[dict(v=R.src * (1 - min(lim) / 100), n=f'{min(lim):g} % limit')] if lim else [], s=[dict(n=R.label(c['name']), c=k, p=V[c['name']]) for c, k in zip(cs, col)], pts=pts))
        lt = [d['tj_max'] for r, d in R.cfg.get('devices', {}).items() if r == R.hot and d.get('tj_max')]
        Tm = {c['name']: [[I, round(min(R.tj(R.R[c['name'], I]), lt[0] if lt else 1e9), 1)] for I in R.loads(c['name'])] for c in cs}
        hi = max(p[1] for v in Tm.values() for p in v)
        ta = R.cfg.get('ambient', 25)
        show = lt and hi > .6 * lt[0]
        top = (lt[0] if show else hi) + (hi - ta) * .06 + 1
        out.append(dict(title=f'{R.hot} temperature against load', sub='Settled, or at the limit' if show else 'Settled', al='Settled temperature against load', x=[0, xm], y=[ta - 2, top], xt=ticks(0, xm), yt=ticks(ta, top), xl='Load current (A)', xu='A', u='°C', dp=0,
                        ref=[dict(v=lt[0], n=f'{lt[0]:g} °C limit')] if show else [], s=[dict(n=R.label(c['name']), c=k, p=Tm[c['name']]) for c, k in zip(cs, col)]))
    c0 = R.cases[0]['name']
    L = R.loads(c0)[-3:][::-1]
    xe = 1.02 * max(min(R.R[c0, I]['log'][-1]['t'], 600) for I in L)
    P = {I: [[round(l['t'], 1), round(l['Tj'].get(R.hot, l['Tmax']), 1)] for l in R.R[c0, I]['log'] if l['t'] <= xe] for I in L}
    hi = max(p[1] for v in P.values() for p in v)
    ta = R.cfg.get('ambient', 25)
    top = hi + (hi - ta) * .06 + 1
    order, last = sorted(L, key=lambda I: -P[I][-1][1]), None
    dy = {}
    for I in order:   # keep the end labels apart
        p = (P[I][-1][0] / xe, 238 * (1 - (P[I][-1][1] - ta) / (top - ta)))
        dy[I] = 4 if last is None or abs(last[0] - p[0]) > .12 or p[1] - last[1] > 14 else 4 + 14 - (p[1] - last[1])
        last = (p[0], p[1] + dy[I] - 4)
    out.append(dict(title=f'{R.hot} temperature over time', sub=R.label(c0), al='Temperature over time', x=[0, xe], y=[ta - 2, top], xt=ticks(0, xe), yt=ticks(ta, top), xl='Time after load-on (s)', xu='s', u='°C', dp=0,
                    s=[dict(n=f'{I:g} A', c='--s1', dots=False, l=f'{I:g} A', dy=dy[I], p=P[I]) for I in L]))
    return out


def tab(head, rows, hl=lambda r: False, txt=False):
    c = lambda v: f'<td class="f">{esc(v)}</td>' if 'passes' in str(v) or '(over)' in str(v) else f'<td>{esc(str(v))}</td>'
    return f'<div class="tw"><table{" class=txt" if txt else ""}><thead><tr>' + ''.join(f'<th>{esc(h)}</th>' for h in head) + '</tr></thead><tbody>' + ''.join(f'<tr{" class=hl" if hl(r) else ""}>' + ''.join(map(c, r)) + '</tr>' for r in rows) + '</tbody></table></div>'


def assumptions(R):
    c, o = R.cfg, []
    o.append(f'The source is held at {R.src:g} V. Only the load changes. The room is at {c.get("ambient", 25):g} °C.')
    o.append('Copper: ' + ', '.join(f'{l["name"]} {l.get("t", .035) * 1e3:g} µm' for l in c['stackup']['layers']) + f'. Board {c["stackup"].get("thickness", 1.6):g} mm thick.')
    same = {}
    for w in c.get('wires', []):
        same.setdefault((w.get('count', 1), w['d'], w.get('length', 100)), []).append(w)
    for L in same.values():
        w = L[0]
        o.append(f'Wire{"s" if len(L) > 1 else ""} {", ".join(q["name"] for q in L)}: {w.get("count", 1)} × {w["d"]:g} mm conductor, {w.get("length", 100):g} mm to a point at room temperature.')
    o.append(f'Resistance outside the board: {R.rest * 1e3:.2f} mΩ, {R.rest_note}.')
    cool = c.get('cooling', {})
    o.append(f'Cooling: film coefficient {cool["h"]:g} W/m²K.' if cool.get('h') else 'Cooling: still air and radiation, with no enclosure and no heatsink.')
    return o + c.get('notes', [])


def build(out, dst):
    data = json.loads((out / 'results.json').read_text(encoding='utf8'))
    R = Results(data)
    c, me, G = R.cfg, json.loads((out / 'geo.json').read_text()), np.load(out / 'geo.npz')
    blob = bytearray()

    def put(a, t):
        blob.extend(b'\0' * (-len(blob) % 4))
        o = len(blob)
        blob.extend(a.tobytes())
        return dict(t=t, o=o, n=int(a.size))

    def q(a, t):
        lo, hi = float(a.min()), float(a.max())
        n = 255 if t == 'u1' else 65535
        return dict(put(np.round((a - lo) / max(hi - lo, 1e-12) * n).astype('<' + t), t), lo=lo, hi=hi)
    v0 = f0 = 0
    M = []
    for i, m in enumerate(me):
        nv, nf = len(G[f'V{i}']), G[f'F{i}'].size
        M.append({**{k: m[k] for k in ('name', 'group', 'color', 'seg', 'layer', 'ref') if k in m}, 'v0': v0, 'nv': nv, 'f0': f0, 'nf': nf})
        v0, f0 = v0 + nv, f0 + nf
    pos = put(np.vstack([G[f'V{i}'] for i in range(len(me))]).astype('<f4').ravel(), 'f4')
    idx = put(np.vstack([G[f'F{i}'] for i in range(len(me))]).astype('<u4').ravel(), 'u4')
    times = c.get('times', [10, 40, 120])
    cs = [k for k in R.cases if k.get('fields', True)]
    nfr = sum(len(R.loads(k['name'])) for k in cs) * (len(times) + 1)
    tt = 'u2' if nfr * v0 < 4e6 else 'u1'
    cases = []
    for k in cs:
        fr, lim, st = [], [], []
        for I in R.loads(k['name']):
            r = R.R[k['name'], I]
            z = np.load(out / 'fields' / f'{k["name"]}_{I:g}.npz')
            if len(z['T0']) != v0:
                raise SystemExit(f'{k["name"]} {I:g} A was run on an older geometry: run simulate.py again for that case')
            L = []
            for i, d in enumerate(r['frames']):
                g = lambda p: {f.split('_')[1]: z[f] for f in z.files if f.startswith(f'{p}{i}_')}
                L.append(dict(T=q(z[f'T{i}'], tt), V={n: q(a, 'u1') for n, a in g('V').items()}, J={n: q(np.log10(np.maximum(a, 1e-2)), 'u1') for n, a in g('J').items()}, hi=float(z[f'T{i}'].max()),
                              offs=d['offs'], cu=sum(a * I for a in d['R']), pcu=sum(d['Pcu']), vout=R.src - I * R.rest - d['Vboard'],
                              dev=[dict(n=n, T=t, v=d['V'].get(n), p=d['P'].get(n)) for n, t in d['Tj'].items()]))
            fr.append(L)
            lim.append(dict(t=r['tlimit'], ref=r['over'], T=c['devices'][r['over']]['tj_max']) if r['tlimit'] is not None else None)
            st.append(r['settled'])
        cases.append(dict(label=R.label(k['name']), loads=R.loads(k['name']), frames=fr, lim=lim, settled=st))
    b = Board(dict(c, stackup=c['stackup']), Path(data.get('base', '.')))
    x0, y0, x1, y1 = b.outline.bounds
    tz, bz = b.thick + b.t[0], -(b.t[-1] if len(b.t) > 1 else 0)
    lab, spots = [], []
    for w in c.get('wires', []):
        up = w.get('side', 'top') == 'top'
        lab.append(dict(text=w.get('label', w['name']), at=[*w['at'], tz + 1.5 if up else bz - 1.5], up=up, k='w'))
    for p in sorted(c.get('components', []), key=lambda p: (p['ref'] != R.hot, p['ref'] not in c.get('devices', {}), p['ref'])):
        S = [G[f'V{i}'] for i, m in enumerate(me) if m.get('ref') == p['ref']]
        if not S:
            continue
        V = np.vstack(S)
        up = p.get('side', 'top') == 'top'
        at = [float(v) for v in ((V[:, 0].min() + V[:, 0].max()) / 2, (V[:, 1].min() + V[:, 1].max()) / 2, V[:, 2].max() if up else V[:, 2].min())]
        dev = p['ref'] in R.runs[0]['log'][-1]['Tj']
        lab.append(dict(text=p['ref'], own=p['ref'], at=at, up=up, k='p', **({'ref': p['ref']} if dev else {})))
        if p['ref'] == R.hot:
            spots.append(dict(name=p['ref'], at=at, up=up, r=4.5 * float(max(np.ptp(V[:, 0]), np.ptp(V[:, 1])))))
    for l in c.get('labels', []):
        up = l.get('side', 'top') == 'top'
        at = [*l['at'], tz if up else bz]
        lab.insert(0, dict(text=l['text'], at=at, up=up, k='n'))
        spots.append(dict(name=l.get('view', l['text']), at=at, up=up, r=l.get('zoom_mm', 10) * 1.7))
    hot = spots[0] if spots and spots[0]['name'] == R.hot else dict(at=[x0 + x1, y0], up=True)
    # face the watched part, a little from one side, so that taller parts do not hide it
    th = float(np.arctan2(hot['at'][1] - (y0 + y1) / 2, hot['at'][0] - (x0 + x1) / 2)) - .4
    seg = lambda L: [[round(v, 3) for v in (*a, *d)] for l in L for a, d in zip(l[:-1], l[1:])]
    silk = [[z, seg(b.silk.get(s, []))] for s, z in (('top', tz + .02), ('bottom', bz - .02)) if b.silk.get(s)]
    ch = charts(R)
    tl = [f'{t:g} s' if t < 120 else f'{t / 60:g} min' for t in times]
    meta = dict(layers=b.names, pos=pos, idx=idx, meshes=M, silk=silk, c=[(x0 + x1) / 2, (y0 + y1) / 2, b.thick / 2], ext=max(x1 - x0, y1 - y0), th=th, hotup=hot['up'], Ta=c.get('ambient', 25), src=R.src, rated=R.rated, times=times, tl=tl, cases=cases, labels=lab, spots=spots, charts=ch)
    rnd = lambda o: {k: rnd(v) for k, v in o.items()} if isinstance(o, dict) else [rnd(v) for v in o] if isinstance(o, (list, tuple)) else float('%.6g' % o) if isinstance(o, float) else o
    # ---- words and tables
    c0 = R.cases[0]['name']
    I = R.rated if (c0, R.rated) in R.R else R.loads(c0)[-1]
    r, lim = R.R[c0, I], c.get('limits', {}).get('regulation_pct', [])
    kp = [(R.fate(r), f'{R.hot} at {I:g} A, {R.label(c0)}'), (f'{R.vout(r):.3f} V', f'output at {I:g} A, from a {R.src:g} V source'), (f'{R.reg(r):.2f} %', f'load regulation at {I:g} A' + (f' (limit {min(lim):g} %)' if lim else ''))]
    if lim:
        kp.append((R.cross(c0, min(lim), 1), f'highest load within {min(lim):g} % regulation'))
    else:
        kp.append((f'{sum(r["log"][-1]["Pcu"]):.2f} W', f'heat in the board copper at {I:g} A'))
    head = f'<h1>{esc(c.get("title", "Board"))}: power integrity and heating</h1><p class="sub">{esc(c.get("subtitle", "Simulated on the assembled board, with the copper taken from the Gerber files."))}</p>' + '<div class="kp">' + ''.join(f'<div><b>{esc(a)}</b><span>{esc(t)}</span></div>' for a, t in kp) + '</div>'
    if c.get('findings'):
        head += '<h2>Findings</h2><ul>' + ''.join(f'<li>{esc(f)}</li>' for f in c['findings']) + '</ul>'
    body = ''
    if len(R.cases) > 1:
        Ls = sorted({i for k in R.cases for i in R.loads(k['name'])})
        body += f'<h2>{esc(R.hot)} temperature by load and case</h2>' + tab(['Load'] + [R.label(k['name']) for k in R.cases], [[f'{i:g} A'] + [R.fate(R.R[k['name'], i]) if (k['name'], i) in R.R else 'not run' for k in R.cases] for i in Ls], lambda q: q[0] == f'{I:g} A')
        body += '<h2>Load regulation by load and case</h2>' + tab(*R.by_load(), lambda q: q[0] == f'{I:g} A')
        body += f'<h2>Cases at {I:g} A</h2>' + tab(['Case', 'Output', 'Regulation', f'{R.hot} drop', f'{R.hot} heat', 'Copper heat', f'{R.hot} temperature'] + [f'{d} temperature' for d in R.others()], [[R.label(k['name'])] + next(q for q in R.table(k['name'])[1] if q[0] == f'{I:g} A')[1:] for k in R.cases if (k['name'], I) in R.R])
    body += f'<h2>Results by load: {esc(R.label(c0))}</h2>' + tab(*R.table(c0), lambda q: q[0] == f'{I:g} A')
    body += f'<h2>Where the voltage goes at {I:g} A</h2>' + tab(['Part of the path', 'Drop'], [[a, f'{v:.1f} mV'] for a, v in R.drops(c0, I)])
    body += '<h2>Charts</h2><div class="charts">' + ''.join(f'<figure><figcaption>{esc(k["title"])}</figcaption><div class="cs">{esc(k["sub"])}</div>' + ('<div class="lg">' + ''.join(f'<span><i style="background:var({s["c"]})"></i>{esc(s["n"])}</span>' for s in k['s']) + '</div>' if len(k['s']) > 1 and not k['s'][0].get('l') else '') + f'<div class="ch" id="c{i}"></div></figure>' for i, k in enumerate(ch)) + '</div>'
    if R.measured():
        body += '<h2>Against measurement</h2>' + tab(['Reading', 'Measured', 'Simulated', 'Result'], R.measured(), txt=True)
    ph = ''
    for p in c.get('photos', []):
        f = Path(data.get('base', '.')) / p['file']
        ph += f'<figure><img alt="{esc(p["caption"])}" src="data:image/{"png" if f.suffix.lower() == ".png" else "jpeg"};base64,{base64.b64encode(f.read_bytes()).decode()}"><figcaption>{esc(p["caption"])}</figcaption></figure>'
    body += f'<h2>Test photographs</h2><div class="ph">{ph}</div>' if ph else ''
    body += '<h2>Assumptions</h2><ul>' + ''.join(f'<li>{esc(a)}</li>' for a in assumptions(R)) + '</ul>'
    t = (ASSETS / 'viewer.html').read_text(encoding='utf8')
    for k, v in (('__TITLE__', esc(c.get('title', 'Board')) + ': power integrity and heating'), ('__HEAD__', head), ('__BODY__', body), ('__META__', json.dumps(rnd(meta), separators=(',', ':')).replace('</', '<\\/')), ('__BIN__', base64.b64encode(zlib.compress(bytes(blob), 9)).decode()), ('__THREE__', (ASSETS / 'three.min.js').read_text(encoding='utf8').replace('</script', '<\\/script'))):
        t = t.replace(k, v)
    dst.write_text(t, encoding='utf8')
    print(f'{dst} {len(t) / 1e6:.1f} MB' + (', over the 16 MB artifact limit: set "fields": false on some cases or use fewer loads' if len(t) > 15.5e6 else ''))
    return R, spots, hot['up']


def browser():
    for p in (os.environ.get('BROWSER_PATH'), shutil.which('msedge'), shutil.which('google-chrome'), shutil.which('chromium'), shutil.which('chrome'), *[str(Path(os.environ.get(v, 'C:/')) / s) for v in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA') for s in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe')], '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'):
        if p and Path(p).exists():
            return p


def shot(page, dst, frag, size=(1100, 900)):
    """Picture of the 3D view. frag: e.g. 'case=0&load=7.3&by=T&view=iso' (by: T, V, J, A; t: frame number)"""
    b = browser()
    if not b:
        raise SystemExit('no Edge or Chrome found: set BROWSER_PATH')
    for n in range(5):
        _shot(b, page, dst, frag, size)
        if Path(dst).exists() and not torn(dst):
            return print(dst)
    print(f'CHECK THIS PICTURE, it may be torn: {dst}' if Path(dst).exists() else f'no picture was made for {frag}')


def torn(f):
    """The browser sometimes repeats the top of the page along the bottom edge. True if the info box starts again down there"""
    from PIL import Image
    a = np.asarray(Image.open(f).convert('L')).astype(int)
    h, w = a.shape
    a = a[:, w // 50:w // 5:3]   # columns that the info box covers
    n, flat = h // 110, np.median(a[-3:])
    row = next((i for i in range(h // 3) if (np.abs(a[i] - flat) > 8).mean() > .5), None)   # top edge of the info box
    return row is None or any(np.abs(a[k:k + n] - a[row:row + n]).mean() < 1 for k in range(h * 2 // 3, h - n))


def _shot(b, page, dst, frag, size):
    Path(dst).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        subprocess.run([b, '--headless=new', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--hide-scrollbars', f'--user-data-dir={d}', f'--window-size={size[0]},{size[1]}', '--force-device-scale-factor=2', '--virtual-time-budget=20000', f'--screenshot={dst}', page.resolve().as_uri() + '#shot=1&' + frag], capture_output=True, timeout=240)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out')
    p.add_argument('page')
    p.add_argument('--shots')
    a = p.parse_args()
    R, spots, up = build(Path(a.out).resolve(), Path(a.page))
    if a.shots:
        d = Path(a.shots).resolve()
        d.mkdir(parents=True, exist_ok=True)
        shown = [k for k in R.cases if k.get('fields', True)]
        for i, k in enumerate(shown):
            if (k['name'], R.rated) in R.R:
                shot(Path(a.page), d / f'temp_{k["name"]}.png', f'case={i}&load={R.rated:g}&by=T&view=iso')
        for f, by in (('density', 'J'), ('drop', 'V')):
            shot(Path(a.page), d / f'{f}.png', f'load={R.rated:g}&by={by}&view={"top" if up else "bot"}')
        # copper that carries its highest density on a layer the outside view does not show
        r, names = R.R.get((shown[0]['name'], R.rated)), [l['name'] for l in R.cfg['stackup']['layers']]
        for l in dict.fromkeys(q['layer'] for q in (r or {}).get('peak', [])):
            if l != names[0 if up else -1]:
                shot(Path(a.page), d / f'density_{l}.png', f'load={R.rated:g}&by=J&view=top&layer={names.index(l)}')
        for i, s in enumerate(spots[1:], 1):
            shot(Path(a.page), d / f'spot{i}.png', f'load={R.rated:g}&by=J&view=s{i}')
