"""Check the solver against textbook answers on simple boards made here. Run once per machine, and after changing model.py."""
import sys
import tempfile
from pathlib import Path

import numpy as np

from model import RHO_CU, Model, volts


def gbr(path, regions=(), flashes=(), clear=()):
    """Small Gerber writer. regions: rectangles [x0,y0,x1,y1]; flashes: (x, y, w, h); clear: round openings (x, y, d)"""
    ap = sorted({tuple(f[2:]) for f in flashes})
    c = lambda v: str(round(v * 1e6))
    s = '%FSLAX46Y46*%\n%MOMM*%\n' + ''.join(f'%ADD{10 + i}R,{w}X{h}*%\n' for i, (w, h) in enumerate(ap)) + 'G01*\n%LPD*%\n'
    for x0, y0, x1, y1 in regions:
        s += f'G36*\nX{c(x0)}Y{c(y0)}D02*\n' + ''.join(f'X{c(x)}Y{c(y)}D01*\n' for x, y in ((x1, y0), (x1, y1), (x0, y1), (x0, y0))) + 'G37*\n'
    for f in flashes:
        s += f'D{10 + ap.index(tuple(f[2:]))}*\nX{c(f[0])}Y{c(f[1])}D03*\n'
    if clear:
        for i, w in enumerate(sorted({q[2] for q in clear})):
            s += f'%ADD{50 + i}C,{w}*%\n%LPC*%\nD{50 + i}*\n' + ''.join(f'X{c(x)}Y{c(y)}D03*\n' for x, y, q in clear if q == w)
    Path(path).write_text(s + 'M02*\n')


def check(name, got, want, tol):
    ok = abs(got / want - 1) <= tol
    print(f'{"PASS" if ok else "FAIL"}  {name}: {got:.5g}, expected {want:.5g} (within {tol:.1%})')
    return ok


def main():
    d, ok = Path(tempfile.mkdtemp()), []
    base = dict(outline=dict(box=[0, 0, 40, 10]), ambient=25, mesh=dict(h=.5),
                stackup=dict(thickness=1.6, layers=[dict(name='TOP', file='t.gbr', t=.035), dict(name='BOT', file='b.gbr', t=.035)]))
    end = [35, 4, 38, 6]
    # 1. a straight 2 mm strip, 30 mm between the terminals
    gbr(d / 't.gbr', [(2, 4, 38, 6)])
    gbr(d / 'b.gbr', [(30, 1, 39, 3)])
    c = dict(base, terminals=dict(A=dict(layer='TOP', rects=[[2, 4, 5, 6]]), B=dict(layer='TOP', rects=[end])), path=[{'from': 'A', 'to': 'B'}])
    m = Model(c, base=d)
    R, V, Q = m.esolve(m.seg[0])
    J = m.jmag(m.seg[0], V, 0)[(m.xc > 10) & (m.xc < 30)][:, (m.yc > 4.2) & (m.yc < 5.8)]
    ok += [check('strip resistance [ohm]', R, RHO_CU * 30e-3 / (2e-3 * 35e-6), .005),
           check('strip current density [A/mm2 per A]', float(np.median(J)), 1 / (2 * .035), .01), check('copper heat equals I2R', float(Q.sum()), R, 1e-6)]
    # 2. the strip changes layer through one plated via
    gbr(d / 't.gbr', [(2, 4, 21, 6)])
    gbr(d / 'b.gbr', [(19, 4, 38, 6)])
    c2 = dict(c, holes=dict(list=[dict(at=[20, 5], d=.5)]), terminals=dict(A=c['terminals']['A'], B=dict(layer='BOT', rects=[end])),
              mesh=dict(h=.5, refine=[[19, 4, 21, 6]], fine=.05))
    m = Model(c2, base=d)
    R, V, _ = m.esolve(m.seg[0])
    X, Y = np.meshgrid(m.xc, m.yc, indexing='ij')
    ring = np.hypot(X - 20, Y - 5) < .24
    drop = float(np.nanmean(V[:, :, m.kcu[0]][ring]) - np.nanmean(V[:, :, m.kcu[1]][ring]))
    ok.append(check('plated via barrel [ohm]', drop, RHO_CU * 1.6e-3 / (np.pi * (.5e-3 - 25e-6) * 25e-6), .12))
    # 3. a heated plate: the rise follows power / (h x area), and heat out equals heat in
    for f in 'tb':
        gbr(d / f'{f}.gbr', [(0, 0, 40, 10)])
    c3 = dict(base, cooling=dict(h=10., emissivity=0.), components=[dict(ref='H1', kind='solids', heat_w=.1, solids=[dict(rect=[0, 0, 40, 10], z=[0, .5], role='body')])])
    m = Model(c3, base=d)
    T, log, _ = m.run(0., tmax=6000, dtmax=200)
    A = 2 * 40e-3 * 10e-3 + 2 * 50e-3 * (1.6 + .07 + .5) * 1e-3
    ok += [check('plate mean surface rise [K]', float((T * m.A).sum() / m.A.sum()) - 25, .1 / (10 * A), .02), check('heat out / heat in', m.balance(0, T)[1] / .1, 1, .01),
           check('reported part temperature [C]', log[-1]['Tj']['H1'], float(T[m.idx[m.die['H1']]].mean()), 1e-4)]
    # 4. device curves
    q = dict(type='mosfet', rds_on=.030, curve=[[25, 1], [125, 1.7], [175, 2.1]])
    ok += [check('MOSFET drop at 125 C [V]', volts(q, 5, 125), .030 * 1.7 * 5, 1e-6), check('body diode limits the drop [V]', volts(dict(q, rds_on=1., body_diode={}), 5, 25), .81, .05)]
    print('ALL PASS' if all(ok) else 'SOME CHECKS FAILED')
    sys.exit(not all(ok))


if __name__ == '__main__':
    main()
