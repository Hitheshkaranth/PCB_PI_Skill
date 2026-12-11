"""3D electro-thermal finite-volume model of an assembled board, built from board.json (mm in, SI inside).

Electrical: each copper segment of the load path is solved in 3D (all layers, plated holes, solder joints) between its two
terminals, at the local copper temperature. Thermal: transient conduction in board, copper, parts and wires, with natural
convection and radiation. The two are coupled through copper resistivity and each device's temperature curve.
"""
import copy
import warnings

import numpy as np
import pyamg
import scipy.sparse as sp
import scipy.sparse.linalg as sla
import shapely
from shapely.geometry import Point, box
from shapely.ops import unary_union

import board as B

warnings.filterwarnings('ignore')
RHO_CU, TC_CU, RHO_SOLDER, KCU = 1.724e-8, .00393, 1.4e-7, 390.
# material: k in plane, k through [W/mK], rho*c [J/m3K]
MAT = dict(cu=(390, 390, 3.45e6), fr4=(.8, .35, 2.0e6), solder=(57, 57, 1.7e6), mold=(.9, .9, 1.9e6), si=(110, 110, 1.65e6),
           alumina=(24, 24, 3.0e6), ceramic=(3, 3, 3.0e6), ferrite=(4, 4, 3.6e6), al=(200, 200, 2.43e6), plastic=(.25, .25, 1.6e6),
           epoxy=(.9, .9, 2.0e6))
COL = dict(cu='#c4c6ca', solder='#b9bcc2', mold='#26282b', alumina='#1a1a1c', ceramic='#9a7b5a', ferrite='#3a3d42', al='#b4b9c1',
           plastic='#3b4a5c', epoxy='#26282b')


def rects(v):
    """One rectangle [x0,y0,x1,y1] or a list of them -> shapely"""
    if v is None:
        return None
    return unary_union([box(*r) for r in ([v] if np.isscalar(v[0]) else v)])


def merge(a, b):
    """Deep-merge dict b over a. A dotted key such as "devices.M1.rds_on" reaches into nested dicts."""
    a = copy.deepcopy(a)
    for k, v in b.items():
        d = a
        *head, last = k.split('.')
        for h in head:
            d = d.setdefault(h, {})
        d[last] = merge(d[last], v) if isinstance(v, dict) and isinstance(d.get(last), dict) else copy.deepcopy(v)
    return a


# ---------------------------------------------------------------- parts -> solids
def solids_of(cfg, zu, zl):
    """Turn components and wires into solids: dict(ref, shape, z=(a, b), mat, role, show). Later ones overwrite earlier ones."""
    out = []

    def add(ref, shape, a, b, mat, side='top', role='part', show=True, color=None, view_only=False):
        if shape is None or shape.is_empty:
            return
        z = (zu + a, zu + b) if side == 'top' else (zl - b, zl - a)
        out.append(dict(ref=ref, shape=shape, z=z, mat=mat, role=role, show=show, color=color or COL.get(mat, '#888888'), view_only=view_only))

    for w in cfg.get('wires', []):
        c = Point(w['at'])
        R, jh, thru = w.get('joint_r', w['d'] * 1.6), w.get('joint_h', .46), w.get('through', True)
        for sd in (['top', 'bottom'] if thru else [w.get('side', 'top')]):
            add(w['name'], c.buffer(R, 24), 0, jh, 'solder', sd, 'joint', False)
            add(w['name'], c.buffer(w['d'] / 2, 24), 0, jh + .2, 'cu', sd, 'core', False)
        if thru:
            out.append(dict(ref=w['name'], shape=c.buffer(w['d'] / 2, 24), z=(zl, zu), mat='cu', role='core', show=False, color='#c98548', view_only=False))

    for c in cfg.get('components', []):
        ref, sd, kind = c['ref'], c.get('side', 'top'), c['kind']
        so, H = c.get('standoff', .06), c.get('height', 1.)
        if kind == 'chip':   # two-pad passive
            (xa, ya), (xb, yb) = c['pads']
            w, pl, ov = c.get('w', 1.25), c.get('pad_l', .9), c.get('overhang', .35)
            vert = abs(ya - yb) > abs(xa - xb)
            for x, y in c['pads']:
                add(ref, box(x - w / 2, y - pl / 2, x + w / 2, y + pl / 2) if vert else box(x - pl / 2, y - w / 2, x + pl / 2, y + w / 2), 0, so, 'solder', sd, show=False)
            x0, x1, y0, y1 = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
            q = (x0 - w / 2, y0 - ov, x0 + w / 2, y1 + ov) if vert else (x0 - ov, y0 - w / 2, x1 + ov, y0 + w / 2)
            add(ref, box(*q), so, so + H, c.get('mat', 'ceramic' if ref[0] == 'C' else 'ferrite' if ref[0] == 'L' else 'alumina'), sd, 'body')
            e = .18 * ((q[3] - q[1]) if vert else (q[2] - q[0]))   # end caps, for the picture only
            for t in ([(q[0], q[1], q[2], q[1] + e), (q[0], q[3] - e, q[2], q[3])] if vert else [(q[0], q[1], q[0] + e, q[3]), (q[2] - e, q[1], q[2], q[3])]):
                add(ref, box(*t).buffer(.015, join_style=2), so - .01, so + H + .015, 'cu', sd, 'cap', view_only=True)
        elif kind == 'ic':   # moulded body on leads, with an optional exposed pad
            add(ref, rects(c['body']), so, so + H, 'mold', sd, 'body')
            for p in c.get('pads', []):
                add(ref, rects(p), 0, so, 'solder', sd, show=False)
                add(ref, rects(p), so, so + c.get('lead_t', .2), 'cu', sd, 'lead')
            if c.get('epad'):
                add(ref, rects(c['epad']), 0, so, 'solder', sd, show=False)
                add(ref, rects(c['epad']), so, so + .2, 'cu', sd, 'lead', False)
            if c.get('die'):
                add(ref, rects(c['die']), so + .2, so + .35, 'si', sd, 'die', False)
        elif kind == 'power':   # exposed-pad power package: solder, paddle, die attach, die, clip, all moulded
            pt, dt, ct, pad = c.get('paddle_t', .25), c.get('die_t', .10), c.get('clip_t', .2), rects(c['paddle'])
            if c.get('die'):
                die = rects(c['die'])
            else:
                x0, y0, x1, y1 = rects(c['body']).intersection(pad).bounds
                k = .5 * (1 - c.get('die_frac', .62))
                die = box(x0 + k * (x1 - x0), y0 + k * (y1 - y0), x1 - k * (x1 - x0), y1 - k * (y1 - y0))
            add(ref, rects(c['body']), so, so + H, 'mold', sd, 'body')
            add(ref, rects(c.get('solder', c['paddle'])), 0, so, 'solder', sd, show=False)
            add(ref, pad, so, so + pt, 'cu', sd, 'lead')
            za = so + pt
            zt = za + .05 + dt
            add(ref, die, za, za + .05, 'solder', sd, 'attach', False)
            add(ref, die, za + .05, zt, 'si', sd, 'die', False)
            if c.get('clip'):
                add(ref, rects(c['clip']), zt, zt + ct, 'cu', sd, 'clip', False)
            for l in c.get('leads', []):
                add(ref, rects(l), 0, so, 'solder', sd, show=False)
                add(ref, rects(l), so, so + pt, 'cu', sd, 'lead')
            for l in c.get('posts', []):   # join the clip down to the leads
                add(ref, rects(l), so + pt, zt + ct, 'cu', sd, 'clip', False)
        elif kind == 'tht':   # body held off the board on pins
            a, b = c['z']
            d, other = c.get('pin_d', .9), 'bottom' if sd == 'top' else 'top'
            add(ref, rects(c['body']), a, b, c.get('mat', 'mold'), sd, 'body')
            for x, y in c['pins']:
                q = Point(x, y).buffer(d / 2, 16)
                add(ref, Point(x, y).buffer(c.get('joint_r', d), 16), 0, .5, 'solder', other, show=False)
                add(ref, q, 0, a, 'cu', sd, 'lead')
                add(ref, q, 0, 1.1, 'cu', other, 'lead')
                out.append(dict(ref=ref, shape=q, z=(zl, zu), mat='cu', role='lead', show=False, color='#c4c6ca', view_only=False))
        elif kind != 'solids':
            raise ValueError(f'{ref}: unknown kind "{kind}". Use chip, ic, power, tht or solids')
        for s in c.get('solids', []):
            add(ref, rects(s['rect']) if 'rect' in s else Point(s['circle'][:2]).buffer(s['circle'][2] / 2, 24), *s['z'], s.get('mat', 'mold'),
                s.get('side', sd), s.get('role', 'part'), s.get('show', True), s.get('color'))
    return out


# ---------------------------------------------------------------- grid helpers
def lines(keys, size, gap, loose=0.):
    """Grid lines through the wanted positions {position: priority}, with cells no larger than size(x).
    Important positions are placed first. One of priority 2 or less is dropped when a line is already within `loose`."""
    out = []
    for k in sorted(keys, key=lambda k: -keys[k]):
        g = max(gap, loose) if keys[k] <= 2 else gap
        if all(abs(k - q) >= g for q in out):
            out.append(k)
    out.sort()
    res = [out[0]]
    for a, b in zip(out[:-1], out[1:]):
        n = max(1, int(np.ceil((b - a) / size((a + b) / 2) - 1e-6)))
        res += list(a + (b - a) * np.arange(1, n + 1) / n)
    return np.array(res)


def cover(G, X, Y, n=6):
    """Fraction of every cell that the shape covers"""
    c = np.zeros((len(X) - 1, len(Y) - 1))
    if G.is_empty:
        return c
    x0, y0, x1, y1 = G.bounds
    i0, i1 = max(np.searchsorted(X, x0, 'right') - 1, 0), min(np.searchsorted(X, x1, 'left'), len(X) - 1)
    j0, j1 = max(np.searchsorted(Y, y0, 'right') - 1, 0), min(np.searchsorted(Y, y1, 'left'), len(Y) - 1)
    if i1 <= i0 or j1 <= j0:
        return c
    f = (np.arange(n) + .5) / n
    xs = (X[i0:i1, None] + np.diff(X)[i0:i1, None] * f).ravel()
    ys = (Y[j0:j1, None] + np.diff(Y)[j0:j1, None] * f).ravel()
    P, Q = np.meshgrid(xs, ys, indexing='ij')
    shapely.prepare(G)
    c[i0:i1, j0:j1] = shapely.contains_xy(G, P, Q).reshape(i1 - i0, n, j1 - j0, n).mean((1, 3))
    return c


# ---------------------------------------------------------------- devices
def volts(d, I, T):
    """Voltage across a device that carries I at junction temperature T"""
    k = d['type']
    if k == 'mosfet':
        c = np.array(d['curve'], float)
        r = np.interp(T, c[:, 0], c[:, 1])
        if T > c[-1, 0]:
            r += (T - c[-1, 0]) * (c[-1, 1] - c[-2, 1]) / (c[-1, 0] - c[-2, 0])
        R, bd = d['rds_on'] * r, d.get('body_diode')
        if bd is None or I <= 0:
            return I * R
        n = 8.617e-5 * (T + 273.15) * np.log(10) * bd.get('n', 1)   # channel in parallel with the body diode
        v = lambda i: bd.get('v1mA', .55) + bd.get('tc', -.002) * (T - 25) + n * (np.log10(max(i, 1e-9)) + 3) + bd.get('rs', .009) * i
        if I * R <= v(1e-6):
            return I * R
        lo, hi = 0., I
        for _ in range(60):
            m = (lo + hi) / 2
            lo, hi = (lo, m) if v(m) > (I - m) * R else (m, hi)
        return (I - lo) * R
    if k == 'resistor':
        return I * d['r'] * (1 + d.get('tcr', 0) * 1e-6 * (T - 25))
    if k == 'diode':
        c = np.array(d['vf'], float)
        return float(np.interp(I, c[:, 0], c[:, 1])) + d.get('tc', -.0015) * (T - 25) if I > 0 else 0.
    raise ValueError(f'unknown device type "{k}". Use mosfet, resistor or diode')


class Model:
    def __init__(s, cfg, brd=None, base='.', f=1.0):
        """f scales every cell size: 0.75 is finer, 1.3 is coarser and quicker"""
        s.cfg = cfg
        s.b = b = brd or B.Board(cfg, base)
        s.Ta = float(cfg.get('ambient', 25.))
        n, s.zc_cu = len(b.cu), []
        for k, l in enumerate(cfg['stackup']['layers']):
            if k == 0:
                z = (b.thick, b.thick + b.t[0])
            elif k == n - 1:
                z = (-b.t[k], 0.)
            else:
                c = b.thick - l['depth'] if 'depth' in l else b.thick * (1 - k / (n - 1))
                z = (c - b.t[k] / 2, c + b.t[k] / 2)
            s.zc_cu.append(z)
        s.zu, s.zl = s.zc_cu[0][1], (s.zc_cu[-1][0] if n > 1 else 0.)
        s.wires = {w['name']: w for w in cfg.get('wires', [])}
        s.dev, s.path = cfg.get('devices', {}), cfg.get('path', [])
        s.term = dict({w: {'wire': w} for w in s.wires}, **cfg.get('terminals', {}))
        refs = {c['ref'] for c in cfg.get('components', [])}
        for e in s.path:
            if 'device' in e and (e['device'] not in s.dev or e['device'] not in refs):
                raise ValueError(f'path device {e["device"]} needs an entry in both devices and components')
        s.sol = solids_of(cfg, s.zu, s.zl)
        s.grid(f)
        s.materials()
        s.segments()
        s.network()

    # ---- grid
    def grid(s, f):
        m = s.cfg.get('mesh', {})
        x0, y0, x1, y1 = s.b.outline.bounds
        ext = max(x1 - x0, y1 - y0)
        h = m.get('h', min(max(ext / 90, .25), 1.)) * f
        hf, hp = m.get('fine', min(h / 4, .06)) * f, m.get('part', max(h * .6, .15)) * f
        ref = [tuple(r) for r in m.get('refine', [])]
        hot = [q['shape'].bounds for q in s.sol if q['role'] in ('die', 'clip', 'core')]
        kx, ky = {x0: 9, x1: 9}, {y0: 9, y1: 9}

        def key(b, p):
            for d, u, v, lo, hi in ((kx, b[0], b[2], x0, x1), (ky, b[1], b[3], y0, y1)):
                for q in (u, v):
                    if lo < q < hi:
                        d[round(q, 4)] = max(p, d.get(round(q, 4), 0))
        for q in s.sol:
            if not q['view_only']:
                key(q['shape'].bounds, 3 if q['role'] in ('die', 'lead', 'clip') else 2)
        for t in s.term.values():
            for r in t.get('rects', []):
                key(r, 5)
        for r in ref:
            key(r, 6)

        def size(lo, hi):
            def g(v):
                if any(r[lo] - 1e-9 <= v <= r[hi] + 1e-9 for r in ref):
                    return hf
                return hp if any(r[lo] - .2 <= v <= r[hi] + .2 for r in hot) else h
            return g
        gap = m.get('gap', min(.05, h / 4))
        s.X, s.Y = lines(kx, size(0, 2), gap, .55 * h), lines(ky, size(1, 3), gap, .55 * h)
        for ax in 'XY':   # split a cell that is over about 3x its neighbour
            v = getattr(s, ax)
            while len(v) < 1500:
                d = np.diff(v)
                bad = [i for i in range(len(d)) if d[i] > 3.2 * min(d[max(i - 1, 0)], d[min(i + 1, len(d) - 1)])]
                if not bad:
                    break
                v = np.sort(np.r_[v, [(v[i] + v[i + 1]) / 2 for i in bad]])
            setattr(s, ax, v)
        kz = {0.: 8, s.b.thick: 8}
        for a, b in s.zc_cu:
            kz[a] = kz[b] = 9
        for q in s.sol:
            for z in q['z']:
                if not q['view_only'] and not any(abs(z - k) < 1e-6 for k in kz):
                    kz[z] = 3 if q['role'] == 'die' else 2
        s.Z = lines(kz, lambda z: max(s.b.thick / 5, .25) if 0 < z < s.b.thick else .45 if -1.5 < z < s.b.thick + 1.5 else 1.5, .015)
        s.xc, s.yc, s.zc = [(a[1:] + a[:-1]) / 2 for a in (s.X, s.Y, s.Z)]
        s.n = (len(s.xc), len(s.yc), len(s.zc))
        s.dx, s.dy, s.dz = [np.diff(a) * 1e-3 for a in (s.X, s.Y, s.Z)]
        s.vol = s.dx[:, None, None] * s.dy[None, :, None] * s.dz[None, None, :]

    def kz(s, a, b):
        return np.where((s.zc > a) & (s.zc < b))[0]

    # ---- thermal properties of every cell
    def materials(s):
        st = s.cfg['stackup']
        fr = (st.get('k_xy', .8), st.get('k_z', .35), 2.0e6)
        mat = dict(MAT, fr4=fr, **{k: tuple(v) for k, v in s.cfg.get('materials', {}).items()})
        s.kxy, s.kzz, s.rc = np.zeros(s.n), np.zeros(s.n), np.zeros(s.n)
        s.ref, s.refs, s.die = -np.ones(s.n, int), [], {}
        bd = cover(s.b.outline, s.X, s.Y) >= .5
        for k in s.kz(s.zl, s.zu):
            for a, v in zip((s.kxy, s.kzz, s.rc), fr):
                a[:, :, k][bd] = v
        s.kcu = [s.kz(*z)[0] for z in s.zc_cu]
        s.cov = [cover(g, s.X, s.Y) for g in s.b.cu]
        for i, (k, c) in enumerate(zip(s.kcu, s.cov)):
            fill = (.3, .3) if i in (0, len(s.kcu) - 1) else fr[:2]   # between features: mask and air outside, resin inside
            for a, u, v in ((s.kxy, KCU, fill[0]), (s.kzz, KCU, fill[1]), (s.rc, 3.45e6, 2e6)):
                a[:, :, k] = np.where(bd, c * u + (1 - c) * v, 0)
        pt = s.cfg.get('holes', {}).get('plating', .025)
        s.hole = []
        pins = [w['at'] for w in s.wires.values()] + [p for c in s.cfg.get('components', []) if c['kind'] == 'tht' for p in c['pins']]
        for h in s.b.holes:
            x, y, r = *h['at'], h['d'] / 2
            c = cover(Point(x, y).buffer(r, 24), s.X, s.Y)
            fill = h.get('fill') or ('solder' if any(np.hypot(p[0] - x, p[1] - y) < max(r, .2) for p in pins) else 'none')
            wall = min(1., 4 * pt / h['d']) if h['plated'] else 0.   # copper share of the hole's area
            s.hole.append(dict(h, cov=c, sg=wall / RHO_CU + {'solder': 1 / RHO_SOLDER, 'cu': 1 / RHO_CU}.get(fill, 0)))
            kk = wall * KCU + dict(solder=57., cu=390., epoxy=.9).get(fill, .03)
            rc = wall * 3.45e6 + (1.7e6 if fill != 'none' else 1e3)
            for k in s.kz(s.zl, s.zu):
                for a, v in ((s.kxy, kk), (s.kzz, kk), (s.rc, rc)):
                    a[:, :, k] = c * v + (1 - c) * a[:, :, k]
        for q in s.sol:
            if q['view_only']:
                continue
            m, ks = cover(q['shape'], s.X, s.Y) >= .5, s.kz(*q['z'])
            if not m.any() or not len(ks):
                continue
            if q['ref'] not in s.refs:
                s.refs.append(q['ref'])
            kx, kz_, rc = mat[q['mat']]
            if q['role'] == 'attach':   # put the part of Rth(j-c) that the paddle and die do not explain into the die attach
                A = q['shape'].area * 1e-6
                rj = s.dev.get(q['ref'], {}).get('rjc', 1.)
                kx = kz_ = (q['z'][1] - q['z'][0]) * 1e-3 / (max(rj - .55 * 4.8e-6 / A, .05) * A)
            for k in ks:
                s.kxy[:, :, k][m], s.kzz[:, :, k][m], s.rc[:, :, k][m] = kx, kz_, rc
                s.ref[:, :, k][m] = s.refs.index(q['ref'])
                if q['role'] == 'die':
                    s.die.setdefault(q['ref'], np.zeros(s.n, bool))[:, :, k][m] = True
                elif q['ref'] in s.die:
                    s.die[q['ref']][:, :, k][m] = False
        for c in s.cfg.get('components', []):   # heat sources without a die: use the whole body
            if c['ref'] not in s.die and (c['ref'] in s.dev or c.get('heat_w')):
                s.die[c['ref']] = (s.ref == s.refs.index(c['ref'])) & (s.kxy < 50)
        for r, m in s.die.items():
            if not m.any():
                raise ValueError(f'{r}: its heat source has no cells. Use a smaller mesh.part')
        s.act = s.rc > 0
        s.N = int(s.act.sum())
        s.idx = -np.ones(s.n, int)
        s.idx[s.act] = np.arange(s.N)

    def links(s, kx, kz, act, idx):
        """Conductance between neighbouring cells"""
        I, J, G = [], [], []
        area = [s.dy[None, :, None] * s.dz[None, None, :], s.dx[:, None, None] * s.dz[None, None, :], s.dx[:, None, None] * s.dy[None, :, None]]
        for ax, d, k in ((0, s.dx, kx), (1, s.dy, kx), (2, s.dz, kz)):
            a, b, sh = [slice(None)] * 3, [slice(None)] * 3, [1, 1, 1]
            a[ax], b[ax], sh[ax] = slice(0, -1), slice(1, None), -1
            a, b = tuple(a), tuple(b)
            h = np.broadcast_to(d.reshape(sh), s.n)
            with np.errstate(divide='ignore', invalid='ignore'):
                g = np.broadcast_to(area[ax], k[a].shape) / (h[a] / (2 * k[a]) + h[b] / (2 * k[b]))
            m = act[a] & act[b] & (g > 0)
            I.append(idx[a][m])
            J.append(idx[b][m])
            G.append(g[m])
        return np.concatenate(I), np.concatenate(J), np.concatenate(G)

    # ---- electrical
    def termcells(s, name):
        """Cells of a terminal, a point on its copper, and its layer (None = all layers)"""
        t = s.term.get(name)
        if t is None:
            raise ValueError(f'no terminal or wire called "{name}"')
        m = np.zeros(s.n, bool)
        if 'wire' in t:
            w = s.wires[t['wire']]
            c = cover(Point(w['at']).buffer(w['d'] / 2, 24), s.X, s.Y)
            zs = [q['z'] for q in s.sol if q['ref'] == w['name'] and q['role'] == 'core']
            m[:, :, s.kz(min(z[0] for z in zs), max(z[1] for z in zs))] = (c >= .5)[:, :, None]
            return m, w['at'], None
        if 'hole' in t:
            x, y = t['hole']
            h = min(s.hole, key=lambda h: np.hypot(h['at'][0] - x, h['at'][1] - y))
            m[:, :, s.kz(s.zl, s.zu)] = (h['cov'] >= .5)[:, :, None]
            return m, h['at'], None
        g = unary_union([box(*r) for r in t.get('rects', [])] + [Point(c[:2]).buffer(c[2] / 2, 24) for c in t.get('circles', [])])
        c, p = cover(g, s.X, s.Y), g.representative_point()
        m[:, :, s.kcu[s.b.layer(t['layer'])]] = c >= min(.5, c.max() * .9)
        return m, (p.x, p.y), t['layer']

    def segments(s):
        """Conductivity map of every copper segment in the path: one net, all layers, plated holes and solder joints"""
        s.seg = []
        for e in s.path:
            if 'device' in e:
                continue
            ma, pa, la = s.termcells(e['from'])
            mb, pb, lb = s.termcells(e['to'])
            na, nb = s.b.net_at(*pa, la), s.b.net_at(*pb, lb)
            if na != nb:
                raise ValueError(f'{e["from"]} (net n{na}) and {e["to"]} (net n{nb}) are not joined by copper')
            isl = [p for (k, p), m in zip(s.b.isl, s.b.net) if m == na]
            on = lambda at, r: min(p.distance(Point(at)) for p in isl) < r + .03
            sg = np.zeros(s.n)
            for h in s.hole:
                if h['plated'] and on(h['at'], h['d'] / 2):
                    for k in s.kz(s.zl, s.zu):
                        sg[:, :, k] += h['cov'] * h['sg']
            for i, k in enumerate(s.kcu):
                g = s.b.net_geom(na, i)
                if not g.is_empty:
                    sg[:, :, k] = np.maximum(sg[:, :, k], cover(g, s.X, s.Y, 10) / RHO_CU)
            for w in s.wires.values():
                if not on(w['at'], w['d'] / 2 + .02):
                    continue
                for q in s.sol:
                    if q['ref'] == w['name']:
                        c, v = cover(q['shape'], s.X, s.Y) >= .5, 1 / (RHO_CU if q['role'] == 'core' else RHO_SOLDER)
                        for k in s.kz(*q['z']):
                            sg[:, :, k] = np.where(c, np.maximum(sg[:, :, k], v), sg[:, :, k])
            act = sg > 0
            n = int(act.sum())
            idx = -np.ones(s.n, int)
            idx[act] = np.arange(n)
            a, b = idx[ma & act], idx[mb & act]
            if not len(a) or not len(b):
                raise ValueError(f'{e["from"]} to {e["to"]}: a terminal covers no conducting cell. Check its position and layer')
            sg[(ma | mb) & act] *= 1e3   # a terminal is at one voltage right up to its edge, not just at its cell centres
            s.seg.append(dict(name=e.get('name', f'Copper, {e["from"]} to {e["to"]}'), share=e.get('share', 1.), net=na, sg=sg, act=act, idx=idx,
                              a=a, b=b, n=n, frm=e['from'], to=e['to']))

    def esolve(s, e, T=None):
        """One amp from terminal a to terminal b. Returns R, potential above b, and heat per cell"""
        sg = e['sg'] if T is None else e['sg'] / (1 + TC_CU * (T - 20))
        i, j, g = s.links(sg, sg, e['act'], e['idx'])
        n = e['n']
        A = sp.coo_matrix((np.r_[-g, -g], (np.r_[i, j], np.r_[j, i])), shape=(n, n)).tocsr()
        A = A + sp.diags(-np.asarray(A.sum(1)).ravel())
        v, fix = np.zeros(n), np.zeros(n, bool)
        v[e['a']] = 1
        fix[e['a']] = fix[e['b']] = True
        _, lab = sp.csgraph.connected_components(A, False)
        ok = lab == lab[e['a'][0]]
        if not ok[e['b']].any():
            raise ValueError(f'{e["name"]}: the mesh breaks this copper. Add a mesh.refine box at its narrowest place')
        fr = ~fix & ok
        b, M = -A[fr][:, fix] @ v[fix], A[fr][:, fr].tocsr()
        v[fr] = sla.spsolve(M.tocsc(), b) if fr.sum() < 4e4 else pyamg.smoothed_aggregation_solver(M).solve(b, tol=1e-10, accel='cg')
        I = (A @ v)[e['a']].sum()
        q, P = g * (v[i] - v[j]) ** 2, np.zeros(n)
        np.add.at(P, i, q / 2)
        np.add.at(P, j, q / 2)
        V, Q = np.full(s.n, np.nan), np.zeros(s.n)
        V[e['act']] = np.where(ok, v / I, np.nan)
        Q[e['act']] = np.where(ok, P / I ** 2, 0)
        return 1 / I, V, Q

    def jmag(s, e, V, layer, T=None):
        """Current density in one copper layer for one amp, A/mm2"""
        k = s.kcu[layer]
        sg = e['sg'][:, :, k] / (1 if T is None else 1 + TC_CU * (T[:, :, k] - 20))
        V = V[:, :, k]

        def flux(V, sg, d):
            a = np.zeros((V.shape[0] + 1, V.shape[1]))
            g = 1 / (d[:-1, None] / 2 / np.maximum(sg[:-1], 1e-9) + d[1:, None] / 2 / np.maximum(sg[1:], 1e-9))
            a[1:-1] = np.nan_to_num(g * (V[:-1] - V[1:]))
            return (a[1:] + a[:-1]) / 2
        f = np.clip(e['sg'][:, :, k] * RHO_CU, .05, 1)
        return np.where(sg > .05 / RHO_CU, np.hypot(flux(V, sg, s.dx), flux(V.T, sg.T, s.dy).T) / f * 1e-6, 0)

    # ---- thermal network: cells, then 24 nodes for every wire
    def network(s):
        i, j, g = s.links(s.kxy, s.kzz, s.act, s.idx)
        pad, Ae = np.pad(s.act, 1), np.zeros(s.n)
        for ax, A in ((0, s.dy[None, :, None] * s.dz[None, None, :]), (1, s.dx[:, None, None] * s.dz[None, None, :]), (2, s.dx[:, None, None] * s.dy[None, :, None])):
            for sh in (-1, 1):
                Ae += np.where(s.act & ~np.roll(pad, -sh, ax)[1:-1, 1:-1, 1:-1], A, 0)
        nw, off = 24, s.N
        I, J, G, C, AA, ends = [i], [j], [g], [(s.rc * s.vol)[s.act]], [Ae[s.act]], []
        s.wid, s.wr, s.wq, s.Dw = {}, {}, {}, np.zeros(0)
        for nm, w in s.wires.items():
            dl, c, d, od = w.get('length', 100.) * 1e-3 / nw, w.get('count', 1), w['d'] * 1e-3, w.get('od', w['d'] + 1.) * 1e-3
            Ac = c * np.pi * d * d / 4 * w.get('strand_fill', .8)
            m = s.termcells(nm)[0]
            kt, face = np.where(m.any((0, 1)))[0], np.zeros(s.n, bool)
            face[:, :, kt[-1] if w.get('side', 'top') == 'top' else kt[0]] = True
            cell, ids, gg = s.idx[m & face & s.act], off + np.arange(nw), KCU * Ac / dl
            off += nw
            I += [cell, ids[:-1]]
            J += [np.full(len(cell), ids[0]), ids[1:]]
            G += [np.full(len(cell), 2 * gg / len(cell)), np.full(nw - 1, gg)]
            C.append(np.full(nw, 3.45e6 * Ac * dl + c * 1.7e6 * np.pi * (od ** 2 - d ** 2) / 4 * dl))
            AA.append(np.full(nw, c * np.pi * od * dl))
            s.Dw = np.r_[s.Dw, np.full(nw, od)]
            s.wid[nm], s.wr[nm] = ids, RHO_CU * dl / Ac
            if w.get('end', 'ambient') == 'ambient':
                ends.append((ids[-1], 2 * gg))
            s.wq[nm] = max([e['share'] for e in s.seg if nm in (e['frm'], e['to'])] or [0.])
        s.Nt, s.C, s.A = off, np.concatenate(C), np.concatenate(AA)
        i, j, g = np.concatenate(I), np.concatenate(J), np.concatenate(G)
        K = sp.coo_matrix((np.r_[-g, -g], (np.r_[i, j], np.r_[j, i])), shape=(off, off)).tocsr()
        s.K, s.end = K + sp.diags(-np.asarray(K.sum(1)).ravel()), np.zeros(off)
        for a, b in ends:
            s.end[a] += b

    def h(s, T):
        """Film coefficient: natural convection on flat faces (Churchill-Chu) and wires (cylinder) plus radiation"""
        c, Ta = s.cfg.get('cooling', {}), s.Ta
        dT, Tf = np.maximum(np.abs(T - Ta), .5), (T + Ta) / 2 + 273.15
        nu, k, L = 1.57e-5 * (Tf / 300) ** 1.75, .0262 * (Tf / 300) ** .85, c.get('length_mm', 20.) * 1e-3
        ra = 9.81 / Tf * dT / (nu * nu / .71)
        hc = k / L * (.68 + .67 * (ra * L ** 3) ** .25 / (1 + (.492 / .71) ** (9 / 16)) ** (4 / 9))
        if len(s.Dw):
            w = slice(s.N, None)
            hc[w] = k[w] / s.Dw * (.6 + .387 * (ra[w] * s.Dw ** 3) ** (1 / 6) / (1 + (.559 / .71) ** (9 / 16)) ** (8 / 27)) ** 2
        if c.get('h'):
            hc[:] = c['h']
        a, b = T + 273.15, Ta + 273.15
        return hc + c.get('emissivity', .9) * 5.67e-8 * (a * a + b * b) * (a + b)

    def full(s, T, fill=np.nan):
        F = np.full(s.n, float(fill))   # a whole-number fill would make an integer array and cut every temperature down
        F[s.act] = T[:s.N]
        return F

    def power(s, I, T, st):
        """Heat per node [W] and a record of every voltage, loss and junction temperature"""
        F = s.full(T, s.Ta)
        tj = {r: float(F[m].mean()) for r, m in s.die.items()}
        key = max([float(F.max())] + list(tj.values()))
        if st.get('key') is None or abs(key - st['key']) > 3:
            st['seg'], st['key'] = [s.esolve(e, F) for e in s.seg], key
        Q, d, vs = np.zeros(s.Nt), dict(Tj=tj, V={}, P={}, R=[], Pcu=[]), 0.

        def put(r, p):
            v = s.vol[s.die[r]]
            Q[s.idx[s.die[r]]] += p * v / v.sum()
        for e, (R, _, q) in zip(s.seg, st['seg']):
            i = I * e['share']
            Q[:s.N] += i * i * q[s.act]
            d['R'].append(R)
            d['Pcu'].append(i * i * R)
            vs += i * R
        for e in s.path:
            if 'device' in e:
                r, i = e['device'], I * e.get('share', 1.)
                v = volts(s.dev[r], i, tj[r])
                put(r, v * i)
                d['V'][r], d['P'][r] = v, v * i
                vs += v
        for c in s.cfg.get('components', []):
            if c.get('heat_w'):
                put(c['ref'], c['heat_w'])
                d['P'][c['ref']] = d['P'].get(c['ref'], 0) + c['heat_w']
        for nm, ids in s.wid.items():
            Q[ids] += (I * s.wq[nm]) ** 2 * s.wr[nm] * (1 + TC_CU * (T[ids] - 20))
        d['Vboard'] = vs
        return Q, d

    def run(s, I, times=(), tmax=1500., stop=None, dt=.25, grow=1.15, dtmax=30.):
        """Heat up from ambient at load I. stop = {ref: limit in °C}. Returns final T, log, snapshots"""
        T, t, st, snaps, ts, stop = np.full(s.Nt, float(s.Ta)), 0., {}, {}, sorted(times), stop or {}
        Q, d = s.power(I, T, st)
        log, ml, hm, rate = [dict(t=0., Tmax=float(s.Ta), **d)], None, None, 0.
        while t < tmax - 1e-6:
            nx = [q for q in ts if q > t + 1e-6]
            dd = min(dt, (nx[0] if nx else tmax) - t, tmax - t)
            Tn = T + rate * dd   # start from the trend of the last step
            for _ in range(2):
                h = s.h(Tn)
                A = s.K + sp.diags(s.C / dd + h * s.A + s.end)
                if ml is None or abs(np.log(dd / hm)) > .4:
                    ml, hm = pyamg.ruge_stuben_solver(A.tocsr(), max_coarse=400).aspreconditioner(), dd
                Tn, bad = sla.cg(A, s.C / dd * T + Q + (h * s.A + s.end) * s.Ta, x0=Tn, rtol=1e-6, atol=0, M=ml, maxiter=300)
                if bad:
                    raise RuntimeError('the thermal solve did not converge')
                Q, d = s.power(I, Tn, st)
            rate, T, t = (Tn - T) / dd, Tn, t + dd
            log.append(dict(t=t, Tmax=float(T[:s.N].max()), **d))
            if any(abs(t - q) < 1e-6 for q in ts):
                snaps[round(t, 3)] = (T.copy(), d)
            if any(d['Tj'].get(r, -1e9) >= lim for r, lim in stop.items()):
                snaps['limit'] = (T.copy(), d)
                break
            a, b = log[-1], log[-2]
            if t > 300 and max([abs(a['Tmax'] - b['Tmax'])] + [abs(a['Tj'][r] - b['Tj'][r]) for r in a['Tj']]) / dd < 2e-4:
                break
            dt = min(dt * grow, dtmax)
        return T, log, snaps

    def balance(s, I, T):
        """Heat in and heat out [W]: equal once settled"""
        Q, _ = s.power(I, T, {})
        return float(Q.sum()), float(((s.h(T) * s.A + s.end) * (T - s.Ta)).sum())

    def part_temps(s, T):
        F = s.full(T, s.Ta)
        return {r: round(float(F[s.ref == i].max()), 1) for i, r in enumerate(s.refs) if (s.ref == i).any()}
