"""Look at the fabrication files before describing the board.

  python inspect_board.py files DIR               list every Gerber/drill file with its size, counts and extents
  python inspect_board.py board board.json OUT    draw each copper layer with a mm grid, silkscreen, net numbers and
                                                  holes, and write nets.json (pads, holes and islands of every net)
  python inspect_board.py neck board.json LAYER X1,Y1 X2,Y2   narrowest copper between two points
"""
import json, sys
from pathlib import Path

import board as B


def files(d):
    from gerbonara import GerberFile
    for f in sorted(p for p in Path(d).rglob('*') if p.is_file()):
        try: head = f.read_text(errors='replace')[:6000]
        except Exception: continue
        if f.suffix.lower() in ('.drl', '.xln', '.exc', '.nc') or 'M48' in head[:200]:
            try:
                h = B.read_drill(f)
                n = h['raw'] if isinstance(h, dict) else h
                print(f'DRILL  {f}  {len(n)} holes, diameters {sorted({round(q[2], 3) for q in n})} mm' + (' (no number format in the file)' if isinstance(h, dict) else ''))
            except Exception as e: print(f'DRILL? {f}  {e}')
        elif '%FS' in head or '%ADD' in head:
            try:
                g = B.read_gerber(f)
                b = g['geom'].bounds
                print(f'GERBER {f}  {g["counts"]}  x {b[0]:.2f}..{b[2]:.2f}  y {b[1]:.2f}..{b[3]:.2f} mm' if b else f'GERBER {f}  empty')
            except Exception as e: print(f'GERBER? {f}  {e!r}')


def show(cfgf, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.path import Path as MP
    from matplotlib.patches import PathPatch
    from shapely.geometry import Point
    cfg, base = B.load(cfgf)
    b = B.Board(cfg, base)
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = b.outline.bounds
    sz = max(x1 - x0, y1 - y0)
    step = next(s for s in (.5, 1, 2, 5, 10, 20, 50) if sz / s <= 32)
    area = {}
    for (k, p), n in zip(b.isl, b.net): area[n] = area.get(n, 0) + p.area
    for k, nm in enumerate(b.names):
        f, ax = plt.subplots(figsize=(3 + 15 * (x1 - x0) / sz, 2 + 15 * (y1 - y0) / sz))
        for (kk, p), n in zip(b.isl, b.net):
            if kk != k: continue
            V, C = [], []
            for r in [p.exterior] + list(p.interiors):
                c = list(r.coords); V += c; C += [MP.MOVETO] + [MP.LINETO] * (len(c) - 2) + [MP.CLOSEPOLY]
            ax.add_patch(PathPatch(MP(V, C), fc=plt.cm.tab20(n % 20), ec='k', lw=.3, alpha=.6))
            q = p.representative_point()
            if p.area > 2e-4 * sz * sz: ax.text(q.x, q.y, f'n{n}', fontsize=8, ha='center', weight='bold')
        for x, y, w, h in b.gerb[k]['pads']: ax.plot(x, y, 'k.', ms=2)
        for h in b.holes: ax.add_patch(plt.Circle(h['at'], h['d'] / 2, fc='w', ec='k' if h['plated'] else 'r', lw=.8))
        side = 'top' if k == 0 else 'bottom' if k == len(b.names) - 1 else None
        for l in b.silk.get(side, []) if side else []: ax.plot(*zip(*l), color='#1240e0', lw=.7)
        ax.plot(*b.outline.exterior.xy, 'k', lw=1.2)
        ax.set_xlim(x0 - .5, x1 + .5); ax.set_ylim(y0 - .5, y1 + .5); ax.set_aspect('equal')
        ax.set_xticks([round(step * i, 2) for i in range(int(x0 // step), int(x1 // step) + 2)]); ax.set_yticks([round(step * i, 2) for i in range(int(y0 // step), int(y1 // step) + 2)])
        ax.grid(alpha=.35); ax.set_title(f'{nm}: seen through the board from the top, mm. nN = net number', fontsize=10)
        f.tight_layout(); f.savefig(out / f'layer_{nm}.png', dpi=80); plt.close(f)
        print(out / f'layer_{nm}.png', f'copper {b.cu[k].area:.1f} mm2 of {b.outline.area:.1f}, thin lines dropped: {b.gerb[k]["dropped"]}')
    nets = []
    for n in sorted(area, key=lambda q: -area[q]):
        e = dict(net=n, area_mm2=round(area[n], 2), layers=sorted({b.names[k] for (k, p), m in zip(b.isl, b.net) if m == n}), pads={}, holes=[])
        for k, nm in enumerate(b.names):
            g = b.net_geom(n, k)
            P = [q for q in b.gerb[k]['pads'] if not g.is_empty and g.covers(Point(q[:2]))]
            if P: e['pads'][nm] = P
            for h in b.holes:
                if not g.is_empty and g.distance(Point(h['at'])) < h['d'] / 2 + .03 and [*h['at'], h['d']] not in e['holes']: e['holes'].append([*h['at'], h['d']])
        nets.append(e)
    (out / 'nets.json').write_text(json.dumps(nets, indent=0))
    print(out / 'nets.json', len(nets), 'nets. Pads are [x, y, width, height]. Largest:')
    for e in nets[:8]: print(f'  n{e["net"]}: {e["area_mm2"]} mm2 on {e["layers"]}, {sum(map(len, e["pads"].values()))} pads, {len(e["holes"])} holes')


def neck(cfgf, layer, a, c):
    cfg, base = B.load(cfgf)
    b = B.Board(cfg, base)
    a, c = [tuple(map(float, q.split(','))) for q in (a, c)]
    n = b.net_at(*a, layer)
    if n != b.net_at(*c, layer): sys.exit('these points are on different nets')
    w = B.min_width(b.net_geom(n, b.layer(layer)), a, c)
    if not w: sys.exit('not joined on this layer alone: check the vias, or try another layer')
    print(f'{w["width"]:.3f} mm, ' + (f'at {tuple(w["at"])}' if w['at'] else 'with no separate neck: the copper is this wide all the way, or the points themselves are the limit. Refine the mesh at the terminals and vias instead'))


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    {'files': files, 'board': show, 'neck': neck}[sys.argv[1]](*sys.argv[2:])
