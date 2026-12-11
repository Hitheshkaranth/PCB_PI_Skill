"""Write a small made-up 4-layer board (Gerbers, drill file, board.json) to copy from and to try the tools on.

  python make_example.py DIR

Path: J1 pin -> shunt R1 -> MOSFET Q1 -> 8 vias to an inner layer -> J2 pin, and back through the ground plane.
"""
import json
import sys
from pathlib import Path

from selftest import gbr

d = Path(sys.argv[1])
d.mkdir(parents=True, exist_ok=True)
VIN, GNDI, VOUT, GNDO = (4, 22), (4, 8), (36, 22), (36, 8)
vias = [(29 + 1.2 * i, 20.4 + 1.2 * j) for i in range(2) for j in range(4)]
ring = lambda p, w=3.2: (*p, w, w)
box = lambda x, y, w, h: [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
shunt = [(12, 22), (17.6, 22)]                                        # 2512 resistor pads
src = [(20.6, 20.1 + 1.27 * i) for i in range(3)]                     # Q1 source leads on the left
gate, tab = (20.6, 20.1 + 1.27 * 3), box(24.6, 22, 4.2, 4.6)          # gate lead, drain tab on the right
gbr(d / 'demo-F_Cu.gbr', [(2, 19, 13.4, 25), (16.2, 19, 21.2, 23.3), (22.4, 19, 32, 25)],
    [(*p, 1.6, 3.2) for p in shunt] + [(*p, 1.2, .7) for p in src + [gate]] + [ring(p) for p in (VIN, GNDI, VOUT, GNDO)])
gbr(d / 'demo-In1_Cu.gbr', [(.5, .5, 39.5, 29.5)], clear=[(*p, 4.) for p in (VIN, VOUT)] + [(*p, 1.) for p in vias])
gbr(d / 'demo-In2_Cu.gbr', [(27, 12, 39.5, 29.5)], clear=[])
gbr(d / 'demo-B_Cu.gbr', [], [ring(p) for p in (VIN, GNDI, VOUT, GNDO)])
O = [(0, 0), (40, 0), (40, 30), (0, 30), (0, 0)]
(d / 'demo-Edge_Cuts.gbr').write_text('%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.1*%\nG01*\nD10*\n' + ''.join(f'X{x * 10 ** 6}Y{y * 10 ** 6}D0{1 if i else 2}*\n' for i, (x, y) in enumerate(O)) + 'M02*\n')
(d / 'demo-PTH.drl').write_text('M48\nMETRIC,TZ\nT1C0.400\nT2C1.600\n%\nG90\nG05\nT1\n' + ''.join(f'X{x:.3f}Y{y:.3f}\n' for x, y in vias) + 'T2\n' + ''.join(f'X{x:.3f}Y{y:.3f}\n' for x, y in (VIN, GNDI, VOUT, GNDO)) + 'M30\n')
leads = [box(*p, 1.2, .7) for p in src]
cfg = dict(
    title='Demo load switch', source_v=12.0, ambient=25, loads=[2, 5, 10, 15], rated_load=10, times=[10, 60],
    stackup=dict(thickness=1.6, layers=[dict(name='F_Cu', file='demo-F_Cu.gbr', t=.035), dict(name='In1', file='demo-In1_Cu.gbr', t=.0175, depth=.2), dict(name='In2', file='demo-In2_Cu.gbr', t=.0175, depth=1.4), dict(name='B_Cu', file='demo-B_Cu.gbr', t=.035)]),
    outline=dict(file='demo-Edge_Cuts.gbr'), holes=dict(files=['demo-PTH.drl'], plating=.025),
    wires=[dict(name='J1+', at=VIN, d=1.5, od=3., length=60, side='bottom', joint_r=1.5), dict(name='J2+', at=VOUT, d=1.5, od=3., length=60, side='bottom', joint_r=1.5),
           dict(name='J1-', at=GNDI, d=1.5, od=3., length=60, side='bottom', joint_r=1.5), dict(name='J2-', at=GNDO, d=1.5, od=3., length=60, side='bottom', joint_r=1.5)],
    components=[dict(ref='R1', part='5 mOhm 2512', kind='chip', pads=shunt, w=3.2, pad_l=1.6, height=.6),
                dict(ref='Q1', kind='power', body=[21.3, 19.4, 26.3, 24.6], paddle=tab, leads=leads + [box(*gate, 1.2, .7)], clip=[20.4, 19.8, 24.5, 22.9], posts=leads, height=1.0)],
    devices=dict(R1=dict(type='resistor', r=.005, tcr=75, tj_max=155), Q1=dict(type='mosfet', rds_on=.004, curve=[[-50, .7], [25, 1], [100, 1.45], [175, 2.0]], rjc=1.1, tj_max=150)),
    parts=dict(LOWR=dict(type='mosfet', rds_on=.002, curve=[[-50, .7], [25, 1], [100, 1.45], [175, 2.0]], rjc=.8, tj_max=150)),
    terminals={'R1.1': dict(layer='F_Cu', rects=[box(*shunt[0], 1.6, 3.2)]), 'R1.2': dict(layer='F_Cu', rects=[box(*shunt[1], 1.6, 3.2)]), 'Q1.S': dict(layer='F_Cu', rects=leads), 'Q1.D': dict(layer='F_Cu', rects=[tab])},
    path=[{'from': 'J1+', 'to': 'R1.1', 'name': 'Input copper'}, {'device': 'R1'}, {'from': 'R1.2', 'to': 'Q1.S', 'name': 'Shunt to Q1'}, {'device': 'Q1'}, {'from': 'Q1.D', 'to': 'J2+', 'name': 'Output copper and vias'}, {'from': 'J2-', 'to': 'J1-', 'name': 'Ground return'}],
    rest_mohm=0, limits=dict(regulation_pct=[2]),
    cases=[dict(name='base', label='4 mOhm fitted'), dict(name='lowr', label='2 mOhm option', part=dict(Q1='LOWR'), loads=[10, 15])],
    mesh=dict(h=.6, refine=[[28.6, 20, 30.8, 24.4]], fine=.15))
(d / 'board.json').write_text(json.dumps(cfg, indent=1), encoding='utf8')
print(d / 'board.json')
