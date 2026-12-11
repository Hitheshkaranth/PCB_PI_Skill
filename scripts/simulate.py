"""Run every case in board.json and write results.

  python simulate.py board.json OUT --check          build the model only: cells, copper resistances, narrow places (seconds)
  python simulate.py board.json OUT                  run all cases, using all but two processor cores
  python simulate.py board.json OUT --only typ,max   run or re-run some cases and keep the others
  options: --jobs N   --coarse F (cell size multiplier for a quick first pass, e.g. 1.5)

Writes OUT/results.json, OUT/fields/*.npz, OUT/geo.npz, OUT/geo.json, OUT/summary.md
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

for v in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[v] = '1'   # one thread per case: the cases run side by side

import numpy as np

import board as B
import geometry
from model import Model, merge
import summary


def cases(cfg):
    """Every (case, load) pair, with the case's own configuration"""
    out = []
    for c in cfg.get('cases') or [dict(name='base', label='Base case')]:
        k = cfg
        for ref, part in c.get('part', {}).items():
            if part not in cfg.get('parts', {}):
                raise ValueError(f'case {c["name"]}: part "{part}" is not in "parts"')
            k = dict(k, devices=dict(k.get('devices', {}), **{ref: cfg['parts'][part]}))
        k = merge(k, c.get('set', {}))
        if 'copper_scale' in c:   # every copper layer thinner or thicker by this factor
            k = merge(k, {'stackup.layers': [dict(l, t=l.get('t', .035) * c['copper_scale']) for l in k['stackup']['layers']]})
        for I in c.get('loads') or cfg['loads']:
            out.append((c, float(I), k))
    return out


def limits(cfg):
    return {r: d['tj_max'] for r, d in cfg.get('devices', {}).items() if d.get('tj_max')}


def tag(name, I):
    return f'{name}_{I:g}'


def run(a):
    c, I, cfg, base, out, f = a
    t0 = time.time()
    try:
        M = Model(cfg, base=base, f=f * c.get('mesh_scale', 1.))
        times = cfg.get('times', [10, 40, 120])
        stop = limits(cfg)
        dense = sorted({*times, 5, 10, 15, 20, 25, 30, 35, 40, 50, 60, 80, 100, 120, *[t for m in cfg.get('measured', []) for t in np.atleast_1d(m.get('t', [])) if not isinstance(t, str)]})
        T, log, sn = M.run(I, dense, tmax=cfg.get('t_max', 1500.), stop=stop)
        qi, qo = M.balance(I, T)
        lim, over = None, None
        if 'limit' in sn:   # time at which the limit was passed, interpolated
            p, e = log[-2], log[-1]
            over = min((r for r in stop if e['Tj'].get(r, -1e9) >= stop[r]), key=lambda r: (stop[r] - p['Tj'][r]) / max(e['Tj'][r] - p['Tj'][r], 1e-9))
            lim = p['t'] + (e['t'] - p['t']) * max(0, stop[over] - p['Tj'][over]) / max(e['Tj'][over] - p['Tj'][over], 1e-9)
        r = dict(case=c['name'], I=I, log=log, tlimit=lim, over=over, settled=lim is None and log[-1]['t'] < cfg.get('t_max', 1500.) - 1, Qin=qi, Qout=qo, parts=M.part_temps(T), cells=M.N, segments=[e['name'] for e in M.seg])
        g = geometry.build(M) if c.get('fields', True) else None
        F = geometry.sample(M, g or [], T, log[-1], I) if g else None
        r['peak'] = F['peak'] if F else []
        if g:
            fr = [geometry.sample(M, g, *sn.get(float(t), (T, log[-1])), I) for t in times] + [F]
            ds = [sn.get(float(t), (T, log[-1]))[1] for t in times] + [log[-1]]
            z = {f'T{i}': q['T'] for i, q in enumerate(fr)}
            z.update({f'{n}{i}_{m}': v.astype('f4') for i, q in enumerate(fr) for n in 'VJ' for m, v in q[n].items()})
            np.savez_compressed(Path(out) / 'fields' / (tag(c['name'], I) + '.npz'), **z)
            r['frames'] = [dict(d, offs=q['offs']) for d, q in zip(ds, fr)]
        r['seconds'] = time.time() - t0
        return r
    except Exception as e:
        import traceback
        return dict(case=c['name'], I=I, error=f'{type(e).__name__}: {e}', trace=traceback.format_exc())


def check(cfg, base, f):
    M = Model(cfg, base=base, f=f)
    print(f'grid {M.n}, {M.N} cells. {"Quick" if M.N < 1.5e5 else "About a minute or more per run" if M.N < 5e5 else "Large: raise mesh.h or crop the board with outline.box"}')
    print('smallest cells in plane: %.3f mm' % (min(M.dx.min(), M.dy.min()) * 1e3))
    tot = 0
    for e in M.seg:
        R, V, _ = M.esolve(e)
        k = int(np.argmax([M.jmag(e, V, l).max() for l in range(len(M.kcu))]))
        j = M.jmag(e, V, k)
        x, y = np.unravel_index(j.argmax(), j.shape)
        print(f'  {e["name"]}: {R * 1e3:.3f} mOhm at 20 C; highest current density on {M.b.names[k]} near ({M.xc[x]:.2f}, {M.yc[y]:.2f}), {j.max():.1f} A/mm2 per amp (a corner value: use inspect_board.py neck for the width)')
        tot += R * e['share']
    for r, m in M.die.items():
        print(f'  {r}: {int(m.sum())} heat-source cells, {M.vol[m].sum() * 1e9:.2f} mm3')
    covered = {c['ref'] for c in cfg.get('components', [])} - set(M.refs)
    if covered:
        print('  WARNING, no cells for:', sorted(covered))
    print(f'board copper in the load path: {tot * 1e3:.3f} mOhm at 20 C')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('board')
    p.add_argument('out')
    p.add_argument('--check', action='store_true')
    p.add_argument('--only', default='')
    p.add_argument('--jobs', type=int, default=0)
    p.add_argument('--coarse', type=float, default=1.)
    a = p.parse_args()
    cfg, base = B.load(a.board)
    if a.check:
        return check(cfg, base, a.coarse)
    out = Path(a.out).resolve()
    (out / 'fields').mkdir(parents=True, exist_ok=True)
    only = {q for q in a.only.split(',') if q}
    todo = [(c, I, k, base, str(out), a.coarse) for c, I, k in cases(cfg) if not only or c['name'] in only]
    if not todo:
        sys.exit('no case matches --only')
    f = out / 'results.json'
    res = [r for r in json.loads(f.read_text(encoding='utf8'))['runs'] if r['case'] not in {t[0]['name'] for t in todo}] if only and f.exists() else []
    g = geometry.build(Model(cfg, base=base, f=a.coarse))
    np.savez_compressed(out / 'geo.npz', **{f'{k}{i}': m[k] for i, m in enumerate(g) for k in ('V', 'F', 's') if k in m})
    (out / 'geo.json').write_text(json.dumps([{k: v for k, v in m.items() if k not in ('V', 'F', 's')} for m in g]))
    n = min(a.jobs or max(1, (os.cpu_count() or 4) - 2), len(todo))
    print(f'{len(todo)} runs, {n} at a time', flush=True)
    t0, bad = time.time(), 0
    order = {(c['name'], I): i for i, (c, I, _) in enumerate(cases(cfg))}
    with mp.Pool(n) as pool:
        for i, r in enumerate(pool.imap_unordered(run, todo), 1):
            if 'error' in r:
                bad += 1
                print(f'[{i}/{len(todo)}] {r["case"]} {r["I"]:g} A FAILED\n{r["trace"]}', flush=True)
                continue
            l = r['log'][-1]
            print(f'[{i}/{len(todo)} {time.time() - t0:.0f} s] {r["case"]} {r["I"]:g} A: ' + ', '.join(f'{k} {v:.1f} C' for k, v in l['Tj'].items())
                  + (f', passes the {r["over"]} limit at {r["tlimit"]:.0f} s' if r['tlimit'] is not None else f', settled at {l["t"]:.0f} s' if r['settled'] else ', NOT settled')
                  + f', board drop {l["Vboard"] * 1e3:.1f} mV, heat in/out {r["Qin"]:.3f}/{r["Qout"]:.3f} W', flush=True)
            res.append(r)
            res.sort(key=lambda q: order.get((q['case'], q['I']), 1e9))
            f.write_text(json.dumps(dict(config=cfg, base=str(base), coarse=a.coarse, runs=res)), encoding='utf8')
    if res:
        (out / 'summary.md').write_text(summary.markdown(json.loads(f.read_text(encoding='utf8'))), encoding='utf8')
        print('wrote', out / 'summary.md')
    if bad:
        sys.exit(f'{bad} of {len(todo)} runs failed')


if __name__ == '__main__':
    main()
