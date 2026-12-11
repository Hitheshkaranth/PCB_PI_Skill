"""Triangle meshes for the 3D view and the figures: copper from the Gerber outlines, parts from the solids the solver uses."""
import numpy as np
import shapely
from shapely.geometry import Point, box
from shapely.ops import unary_union

from board import polys
from model import lines

WIRE_COL = ['#e8e8e4', '#c0392b', '#2b2b2b', '#d4a017', '#2e6da4', '#3c8c5a']


def tile(G, X, Y):
    """Triangulate a shape cut up by a grid, so that colours can vary across it"""
    P, T, ix = [], [], {}

    def vid(x, y):
        k = (round(x, 4), round(y, 4))
        if k not in ix:
            ix[k] = len(P)
            P.append(k)
        return ix[k]
    for g in polys(G):
        shapely.prepare(g)
        x0, y0, x1, y1 = g.bounds
        I = range(max(np.searchsorted(X, x0, 'right') - 1, 0), min(np.searchsorted(X, x1, 'left'), len(X) - 1))
        J = range(max(np.searchsorted(Y, y0, 'right') - 1, 0), min(np.searchsorted(Y, y1, 'left'), len(Y) - 1))
        for i in I:
            for j in J:
                c = box(X[i], Y[j], X[i + 1], Y[j + 1])
                if g.contains_properly(c):
                    a, b, d, e = vid(X[i], Y[j]), vid(X[i + 1], Y[j]), vid(X[i + 1], Y[j + 1]), vid(X[i], Y[j + 1])
                    T += [(a, b, d), (a, d, e)]
                elif g.intersects(c):
                    for q in polys(g.intersection(c)):
                        for t in shapely.constrained_delaunay_triangles(q.simplify(.004)).geoms:
                            r = list(shapely.geometry.polygon.orient(t).exterior.coords)[:3]
                            v = [vid(*p) for p in r]
                            if len(set(v)) == 3:
                                T.append(tuple(v))
    return np.array(P, float).reshape(-1, 2), np.array(T, int).reshape(-1, 3)


def extrude(G, za, zb, X, Y):
    """Tiled top and bottom faces plus side walls"""
    P, T = tile(G, X, Y)
    n = len(P)
    V, F, o = [np.c_[P, np.full(n, zb)], np.c_[P, np.full(n, za)]], [T, T[:, ::-1] + n], 2 * n
    for g in polys(G):
        for r in [g.exterior] + list(g.interiors):
            c = np.array(r.simplify(.004).segmentize(max(np.diff(X).max(), .3)).coords)
            m = len(c) - 1
            V += [np.c_[c[:-1], np.full(m, za)], np.c_[c[1:], np.full(m, za)], np.c_[c[1:], np.full(m, zb)], np.c_[c[:-1], np.full(m, zb)]]
            k = np.arange(m) + o
            F += [np.c_[k, k + m, k + 2 * m], np.c_[k, k + 2 * m, k + 3 * m]]
            o += 4 * m
    return np.vstack(V), np.vstack(F)


def dome(x, y, R, h, r, up, z):
    """Solder joint: a surface of revolution"""
    prof = [(R, 0), (R * .9, h * .4), (R * .6, h), (r * 1.2, h * 1.6), (.01, h * 1.6)]
    n, s = 24, 1 if up else -1
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    V = np.array([[x + q * np.cos(t), y + q * np.sin(t), z + s * v] for q, v in prof for t in a])
    F = [f for i in range(len(prof) - 1) for k in range(n) for A, B in [(i * n + k, i * n + (k + 1) % n)] for f in ((A, B, B + n), (A, B + n, A + n))]
    return V, np.array(F)


def tube(at, out, od, length, up, z):
    """A wire that leaves the board and bends outwards. Returns vertices, faces, distance along the wire per vertex"""
    R, rise, m = od * 1.3, od, 12
    L = min(length, max(6 * od, 9.))
    q = np.linspace(0, L, 18)
    a = np.clip((q - rise) / R, 0, np.pi / 2)
    rem = np.maximum(q - rise - R * np.pi / 2, 0)
    u, w, tu, tw = R * (1 - np.cos(a)) + rem, np.minimum(q, rise) + R * np.sin(a), np.sin(a), np.cos(a)
    d, sd = np.array(out) / (np.hypot(*out) or 1), 1 if up else -1
    nv = np.array([-d[1], d[0]])
    V = []
    for i in range(len(q)):
        for k in range(m):
            c, s = od / 2 * np.cos(2 * np.pi * k / m), od / 2 * np.sin(2 * np.pi * k / m)
            xy = np.array(at) + d * (u[i] - s * tw[i]) + nv * c
            V.append([*xy, z + sd * (w[i] + s * tu[i])])
    F = [f for i in range(len(q) - 1) for k in range(m) for A, B in [(i * m + k, i * m + (k + 1) % m)] for f in ((A, A + m, B + m), (A, B + m, B))]
    return np.array(V), np.array(F), np.repeat(q, m)


def build(M):
    """List of meshes dict(name, group, color, V, F, and net/layer/seg or wire/s) for a Model"""
    b, cfg, out = M.b, M.cfg, []
    x0, y0, x1, y1 = b.outline.bounds
    ext = max(x1 - x0, y1 - y0)
    hv, ref = max(.35, ext / 75), cfg.get('mesh', {}).get('refine', [])

    def grid(h, fine=True):
        sz = lambda lo, hi: lambda v: max(h / 5, .08) if fine and any(r[lo] <= v <= r[hi] for r in ref) else h
        kx, ky = {x0: 9, x1: 9}, {y0: 9, y1: 9}
        for r in ref if fine else []:
            for k, u, v, lo, hi in ((kx, r[0], r[2], x0, x1), (ky, r[1], r[3], y0, y1)):
                k.update({q: 5 for q in (u, v) if lo < q < hi})
        return lines(kx, sz(0, 2), .02), lines(ky, sz(1, 3), .02)

    def add(name, group, color, V, F, **k):
        if len(F):
            out.append(dict(name=name, group=group, color=color, V=np.asarray(V, float), F=np.asarray(F, int), **k))
    G, C = grid(hv), grid(hv * 1.6, False)
    holes = unary_union([Point(h['at']).buffer(h['d'] / 2, 8) for h in b.holes if h['d'] > .25]) if b.holes else box(0, 0, 0, 0)
    add('Board', 'board', '#1d5b3a', *extrude(b.outline.difference(holes), 0, b.thick, *C))
    net = {}
    for i, e in enumerate(M.seg):
        net.setdefault(e['net'], i)
    for k, z in enumerate(M.zc_cu):
        for n, i in net.items():
            g = b.net_geom(n, k).difference(holes)
            if not g.is_empty:
                add(f'{M.seg[i]["name"]} ({b.names[k]})', 'copper', '#c98548', *extrude(g, *z, *G), seg=i, layer=k)
        g = unary_union([p for (kk, p), n in zip(b.isl, b.net) if kk == k and n not in net]).difference(holes)
        if not g.is_empty:
            add(f'Other copper ({b.names[k]})', 'copper', '#b87a45', *extrude(g, *z, *C), layer=k)
    by = {}
    for q in M.sol:
        if q['show']:
            by.setdefault((q['ref'], q['color'], q['role'] == 'body'), []).append(q)
    for (ref, col, body), L in by.items():
        V, F, o = [], [], 0
        for q in L:
            a, c, d, e = q['shape'].bounds
            h = max(.4, max(d - a, e - c) / 14)
            v, f = extrude(q['shape'], *q['z'], lines({a: 1, d: 1}, lambda _: h, .01), lines({c: 1, e: 1}, lambda _: h, .01))
            V.append(v)
            F.append(f + o)
            o += len(v)
        comp = next((c for c in cfg.get('components', []) if c['ref'] == ref), {})
        add(ref + (f' {comp["part"]}' if comp.get('part') else '') + ('' if body else ' leads'), 'parts', col, np.vstack(V), np.vstack(F), ref=ref)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for i, (nm, w) in enumerate(M.wires.items()):
        x, y = w['at']
        for up in ([True, False] if w.get('through', True) else [w.get('side', 'top') == 'top']):
            add(nm + ' solder joint', 'solder', '#b9bcc2', *dome(x, y, w.get('joint_r', w['d'] * 1.6), w.get('joint_h', .46), w['d'] / 2, up, M.zu if up else M.zl))
        up, d = w.get('side', 'top') == 'top', w.get('dir')
        if d is None:   # leave over the nearest board edge
            d = max(((-1, 0), x0 - x), ((1, 0), x - x1), ((0, -1), y0 - y), ((0, 1), y - y1), key=lambda q: q[1])[0]
        V, F, s = tube((x, y), d, w.get('od', w['d'] + 1), w.get('length', 100.), up, (M.zu if up else M.zl))
        add(nm + ' wire', 'wires', w.get('color', WIRE_COL[i % len(WIRE_COL)]), V, F, wire=nm, s=s)
    return out


def sample(M, meshes, T, d, I):
    """Temperature on every vertex, and voltage lost and current density on the load-path copper"""
    from scipy.interpolate import RegularGridInterpolator as RGI
    from scipy.ndimage import distance_transform_edt as edt
    C = (M.xc, M.yc, M.zc)
    ax = [np.r_[a[0] - 1, a, a[-1] + 1] for a in C]
    sp = [np.gradient(a).mean() for a in C]

    def filler(bad):
        i = tuple(edt(bad, sampling=sp, return_distances=False, return_indices=True))
        return lambda A: RGI(ax, np.pad(A[i], 1, mode='edge'), bounds_error=False, fill_value=None)
    clip = lambda P: np.clip(P, [a[0] for a in ax], [a[-1] for a in ax])
    F = M.full(T, M.Ta)
    fT = filler(~M.act)(F)
    es = [M.esolve(e, F) for e in M.seg]
    Ts, V, J, pk = [], {}, {}, []
    offs, v = [], 0.   # volts lost before each segment starts
    k = 0
    for e in M.path:
        if 'device' in e:
            v += d['V'][e['device']]
        else:
            offs.append(v)
            v += es[k][0] * I * M.seg[k]['share']
            k += 1
    Jm = [[M.jmag(e, es[i][1], l, F) * I * e['share'] for l in range(len(M.kcu))] for i, e in enumerate(M.seg)]
    for i, e in enumerate(M.seg):
        a = np.array([j.max() for j in Jm[i]])
        l = int(a.argmax())
        # the peak cell sits at a corner and grows as the mesh shrinks, so also give the 99th percentile by heat
        x, y = np.unravel_index(Jm[i][l].argmax(), Jm[i][l].shape)
        pk.append(dict(J=float(a[l]), layer=M.b.names[l], at=[round(float(M.xc[x]), 2), round(float(M.yc[y]), 2)], Tmax=float(F[e['act']].max())))
    for n, m in enumerate(meshes):
        if 'wire' in m:
            ids = M.wid[m['wire']]
            L = M.wires[m['wire']].get('length', 100.)
            Ts.append(np.interp(m['s'], (np.arange(len(ids)) + .5) * L / len(ids), T[ids]))
            continue
        P = clip(m['V'])
        Ts.append(fT(P))
        if 'seg' in m:
            i, e, l = m['seg'], M.seg[m['seg']], m['layer']
            kz, i0 = M.kcu[l], I * e['share']
            on = (e['sg'][:, :, kz] > .5 * 5.8e7) & np.isfinite(es[i][1][:, :, kz])
            if not on.any():
                continue
            ii = tuple(edt(~on, sampling=sp[:2], return_distances=False, return_indices=True))
            f2 = lambda A: RGI(ax[:2], np.pad(A[ii], 1, mode='edge'), bounds_error=False, fill_value=None)(P[:, :2])
            V[n] = np.maximum((es[i][0] - f2(es[i][1][:, :, kz])) * i0, 0)
            J[n] = np.maximum(f2(Jm[i][l]), 0)
    return dict(T=np.concatenate(Ts).astype('f4'), V=V, J=J, offs=offs, peak=pk)
