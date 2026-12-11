"""Read Gerber and drill files into shapely geometry (mm) and find the copper nets."""
import json, math, re, warnings
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

warnings.filterwarnings('ignore')


def _arc(p1, p2, c, cw, n=32):
    a0, a1 = math.atan2(p1[1] - c[1], p1[0] - c[0]), math.atan2(p2[1] - c[1], p2[0] - c[0])
    if cw and a1 >= a0 - 1e-9: a1 -= 2 * math.pi
    if not cw and a1 <= a0 + 1e-9: a1 += 2 * math.pi
    r = math.dist(p1, c)
    k = max(2, int(n * abs(a1 - a0) / math.pi))
    return [(c[0] + r * math.cos(a0 + (a1 - a0) * i / k), c[1] + r * math.sin(a0 + (a1 - a0) * i / k)) for i in range(k + 1)]


def _shape(p):
    t = type(p).__name__
    if t == 'Circle': return Point(p.x, p.y).buffer(p.r, 32)
    if t == 'Rectangle':
        b = box(-p.w / 2, -p.h / 2, p.w / 2, p.h / 2)
        return shapely.affinity.translate(shapely.affinity.rotate(b, p.rotation, origin=(0, 0), use_radians=True), p.x, p.y)
    if t == 'Line':
        a, b = (p.x1, p.y1), (p.x2, p.y2)
        return (LineString([a, b]) if a != b else Point(a)).buffer(p.width / 2, 16)
    if t == 'Arc':
        return LineString(_arc((p.x1, p.y1), (p.x2, p.y2), (p.cx, p.cy), p.clockwise)).buffer(p.width / 2, 16)
    if t == 'ArcPoly':
        out = []
        for a, b, (cw, c) in p.segments:
            out += [a] if cw is None else _arc(a, b, c, cw)[:-1]
        return Polygon(out).buffer(0) if len(out) > 2 else Polygon()
    raise ValueError('unknown primitive ' + t)


def read_gerber(path, min_track=0.0):
    """Return dict(geom, lines, pads, counts). min_track drops thin drawn lines, e.g. a board outline on a copper film."""
    from gerbonara import GerberFile
    g = GerberFile.open(str(path))
    geom, dark, lines, pads, dropped = [], [], [], [], 0
    current = None

    def flush():
        nonlocal dark, current
        if dark:
            u = unary_union(dark)
            current_geom = geom[0] if geom else Polygon()
            geom[:] = [current_geom.union(u) if current else current_geom.difference(u)]
            dark = []

    for o in g.objects:
        kind = type(o).__name__
        for p in o.to_primitives('mm'):
            t = type(p).__name__
            if kind in ('Line', 'Arc'):
                if t == 'Line': lines.append([(p.x1, p.y1), (p.x2, p.y2)])
                elif t == 'Arc': lines.append(_arc((p.x1, p.y1), (p.x2, p.y2), (p.cx, p.cy), p.clockwise))
                if p.width < min_track - 1e-9:
                    dropped += 1
                    continue
            pol = bool(p.polarity_dark)
            if pol != current:
                flush()
                current = pol
            s = _shape(p)
            dark.append(s)
            if kind == 'Flash' and pol:
                b = s.bounds
                pads.append([round((b[0] + b[2]) / 2, 4), round((b[1] + b[3]) / 2, 4), round(b[2] - b[0], 4), round(b[3] - b[1], 4)])
    flush()
    from collections import Counter
    return dict(geom=geom[0].buffer(0) if geom else Polygon(), lines=lines, pads=pads, dropped=dropped,
                counts=dict(Counter(type(o).__name__ for o in g.objects)))


def read_drill(path):
    """Return [x, y, diameter, plated] in mm. Falls back to the Allegro layout (hole sizes in comments, M00 tool changes)."""
    from gerbonara import ExcellonFile
    try:
        e = ExcellonFile.open(str(path))
        out = []
        for o in e.objects:
            t = getattr(o, 'aperture', None) or o.tool
            for p in o.to_primitives('mm'):
                if type(p).__name__ == 'Circle': out.append([p.x, p.y, 2 * p.r, getattr(t, 'plated', True) is not False])
                elif type(p).__name__ == 'Line':
                    out += [[p.x1, p.y1, p.width, True], [p.x2, p.y2, p.width, True]]
        return out
    except Exception as err:
        s = Path(path).read_text(errors='replace')
        tools = re.findall(r'Holesize\s+\d+\.\s*=\s*([\d.]+).*?(NON_PLATED|NON-PLATED|PLATED)\s+(MM|MILS|INCH\w*)?\s*Quantity\s*=\s*(\d+)', s)
        if not tools: raise ValueError(f'{path}: {err}. Give the holes in board.json under holes.list instead.')
        raw, k, x, y = [], 0, 0, 0
        for ln in s.splitlines():
            ln = ln.strip()
            if ln.startswith((';', '%', 'G')): continue
            if ln == 'M00': k += 1; continue
            if ln == 'M30': break
            r = re.match(r'R(\d+)(?:X(-?\d+))?(?:Y(-?\d+))?$', ln)
            if r:
                for _ in range(int(r[1])):
                    x += int(r[2] or 0); y += int(r[3] or 0); raw.append((x, y, k))
                continue
            m = re.match(r'(?:X(-?\d+))?(?:Y(-?\d+))?$', ln)
            if m and ln:
                x, y = int(m[1]) if m[1] else x, int(m[2]) if m[2] else y
                raw.append((x, y, k))
        if len(raw) != sum(int(t[3]) for t in tools):
            raise ValueError(f'{path}: read {len(raw)} holes, the header says {sum(int(t[3]) for t in tools)}')
        u = {'MM': 1, 'MILS': .0254, '': 1}.get(tools[0][2], 25.4)
        # the number of decimals is not in the file: the caller scales by matching pads (see Board)
        return dict(raw=[[a, b, float(tools[k][0]) * u, not tools[k][1].startswith('NON')] for a, b, k in raw])


def _scale_holes(h, bounds):
    if not isinstance(h, dict): return h
    for dec in (5, 4, 3, 6, 2):
        for u in (1, 25.4):
            f = u / 10 ** dec
            P = [[a * f, b * f, d, p] for a, b, d, p in h['raw']]
            x0, x1, y0, y1 = min(q[0] for q in P), max(q[0] for q in P), min(q[1] for q in P), max(q[1] for q in P)
            if x0 > bounds[0] and x1 < bounds[2] and y0 > bounds[1] and y1 < bounds[3] and (x1 - x0 > .15 * (bounds[2] - bounds[0]) or y1 - y0 > .15 * (bounds[3] - bounds[1])):
                return P
    raise ValueError('drill units could not be worked out: give the holes under holes.list')


def polys(g):
    return [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and p.area > 1e-6]


class Board:
    """Copper layers from top to bottom, holes, board outline and nets."""

    def __init__(s, cfg, base='.'):
        base = Path(base)
        s.cfg = cfg
        st = cfg['stackup']
        rd = lambda f, **k: read_gerber(base / f, **k)
        mt = cfg.get('min_track', 0)
        s.names = [l['name'] for l in st['layers']]
        s.gerb = [rd(l['file'], min_track=l.get('min_track', mt)) for l in st['layers']]
        s.t = [l.get('t', .035) for l in st['layers']]
        s.thick = st.get('thickness', 1.6)
        o = cfg.get('outline', {})
        if 'box' in o: s.outline = box(*o['box'])
        elif 'polygon' in o: s.outline = Polygon(o['polygon'])
        elif 'file' in o:
            L = rd(o['file'])['lines']
            P = list(shapely.polygonize([LineString(l) for l in unary_union([LineString(l) for l in L]).geoms] if len(L) > 1 else [LineString(L[0])]).geoms)
            if not P: raise ValueError('the outline file has no closed shape: use outline.box')
            big = max(P, key=lambda p: Polygon(p.exterior).area)
            s.outline = Polygon(big.exterior).difference(unary_union([p for p in P if p is not big and big.interiors and Polygon(big.exterior).contains(p) and not p.equals(big)]) if big.interiors else Polygon())
        else: raise ValueError('board.json needs outline.box, outline.polygon or outline.file')
        s.cu = [g['geom'].intersection(s.outline) for g in s.gerb]
        s.holes = []
        H = cfg.get('holes', {})
        for f in H.get('files', []):
            f = {'file': f} if isinstance(f, str) else f
            for x, y, d, pl in _scale_holes(read_drill(base / f['file']), s.outline.buffer(.5).bounds):
                s.holes.append(dict(at=[x, y], d=d, plated=f.get('plated', pl)))
        for h in H.get('list', []): s.holes.append(dict(dict(plated=True), **h))
        s.silk = {k: (rd(v)['lines'] if v else []) for k, v in cfg.get('silk', {}).items()}
        s._nets()

    def _nets(s):
        """Number the copper islands, joining layers through plated holes."""
        s.isl = [(k, p) for k, g in enumerate(s.cu) for p in polys(g)]
        par = list(range(len(s.isl)))

        def find(i):
            while par[i] != i: par[i] = par[par[i]]; i = par[i]
            return i
        for h in s.holes:
            if not h['plated']: continue
            c = Point(h['at']).buffer(h['d'] / 2 + .03)
            hit = [i for i, (k, p) in enumerate(s.isl) if p.intersects(c)]
            for a in hit[1:]: par[find(a)] = find(hit[0])
        roots = {}
        s.net = [roots.setdefault(find(i), len(roots)) for i in range(len(s.isl))]

    def layer(s, name):
        if name not in s.names: raise ValueError(f'no copper layer "{name}": the layers are {s.names}')
        return s.names.index(name)

    def net_at(s, x, y, layer=None):
        ks = range(len(s.cu)) if layer is None else [s.layer(layer)]
        c = [(p.distance(Point(x, y)), i) for i, (k, p) in enumerate(s.isl) if k in ks]
        d, i = min(c)
        if d > .6: raise ValueError(f'no copper within 0.6 mm of ({x}, {y})' + (f' on {layer}' if layer else ''))
        return s.net[i]

    def net_geom(s, n, k):
        return unary_union([p for (kk, p), m in zip(s.isl, s.net) if m == n and kk == k])


def load(path):
    path = Path(path).resolve()
    cfg = json.loads(path.read_text(encoding='utf8'))
    return cfg, path.parent


def min_width(poly, a, b):
    """Narrowest copper width (mm) that current must pass between points a and b on one layer, and where it is.
    Open the polygon by a disc of growing radius until a and b separate."""
    a, b = Point(a), Point(b)

    def joined(r):
        e = polys(poly.buffer(-r, 16))
        near = lambda q: {i for i, p in enumerate(e) if p.distance(q) < r + .35}
        return bool(near(a) & near(b))
    lo, hi = 0., 30.
    if not joined(1e-3): return None
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if joined(m) else (lo, m)
    # location: the closest approach of the two pieces just after they separate
    e = polys(poly.buffer(-(hi + 2e-3), 16))
    at = None
    if len(e) > 1:
        pa, pb = min(e, key=lambda p: p.distance(a)), min(e, key=lambda p: p.distance(b))
        if pa is not pb:
            l = shapely.shortest_line(pa, pb)
            at = [round(l.centroid.x, 3), round(l.centroid.y, 3)]
    return dict(width=round(2 * lo, 4), at=at)
