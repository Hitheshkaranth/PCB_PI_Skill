"""Write the Word report, or add it as an appendix to a copy of an existing document.

  python make_report.py OUT report.docx --shots DIR
  python make_report.py OUT new.docx --shots DIR --base existing.docx --title "APPENDIX C: SIMULATION"

--base is only read. The result is a new file, with the appendix after its last page, in that document's own styles.
Captions are real Word caption fields and continue its numbering. Update contents lists in Word (Ctrl+A, F9).
"""
import argparse
import io
import json
import re
from pathlib import Path

import docx
import matplotlib
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt

from make_viewer import assumptions, charts
from summary import Results

matplotlib.use('Agg')
import matplotlib.pyplot as plt

COL = {'--s1': '#257de0', '--s2': '#f47230', '--s3': '#00b894'}
nb = lambda s: re.sub(r'(?<=\d) (?=(?:°C|%|A|V|W|s|mV|mm|mΩ|µm|W/m²K|A/mm²)(?![\w]))', ' ', str(s))


class Doc:
    def __init__(s, base):
        s.d = docx.Document(base) if base else docx.Document()
        s.new, s.names = not base, {t.name for t in s.d.styles}
        if s.new:
            s.d.styles['Normal'].font.name, s.d.styles['Normal'].font.size = 'Calibri', Pt(11)
            for q in s.d.sections:
                q.page_width, q.page_height = Mm(210), Mm(297)
                q.left_margin = q.right_margin = Mm(22)
        q = s.d.sections[-1]
        s.width = q.page_width - q.left_margin - q.right_margin
        t = '\n'.join(p.text for p in s.d.paragraphs)
        s.n = {k: max([int(v) for v in re.findall(rf'(?m)^\s*{k}\s+(\d+)\s*[:.\-–]', t)] or [0]) for k in ('Figure', 'Table')}
        s.start = dict(s.n)

    def head(s, t, lvl=1):
        n = f'Heading {lvl}'
        if n in s.names:
            return s.d.add_paragraph(nb(t), style=n)
        p = s.d.add_paragraph()
        r = p.add_run(nb(t))
        r.bold, r.font.size, p.paragraph_format.keep_with_next = True, Pt({1: 15, 2: 12.5}.get(lvl, 11.5)), True

    def para(s, t):
        p = s.d.add_paragraph(nb(t))
        p.paragraph_format.space_after = Pt(6)

    def bullets(s, L):
        for t in L:
            s.d.add_paragraph(nb(t) if 'List Bullet' in s.names else '•  ' + nb(t), style='List Bullet' if 'List Bullet' in s.names else None)

    def cap(s, kind, t):
        s.n[kind] += 1
        p = s.d.add_paragraph(style='Caption' if 'Caption' in s.names else None)
        p.alignment, p.paragraph_format.keep_with_next = AL.CENTER, kind == 'Table'
        p.add_run(kind + ' ')
        for i, (tp, tx) in enumerate((('begin', None), (None, f' SEQ {kind} \\* ARABIC '), ('separate', None), (None, str(s.n[kind])), ('end', None))):
            r = p.add_run()
            if tp:
                e = OxmlElement('w:fldChar')
                e.set(qn('w:fldCharType'), tp)
            else:
                e = OxmlElement('w:instrText' if i == 1 else 'w:t')
                e.text = tx
                e.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            r._r.append(e)
        p.add_run(': ' + nb(t))
        return s.n[kind]

    def pic(s, f, w, alt):
        p = s.d.add_paragraph()
        p.alignment, p.paragraph_format.keep_with_next = AL.CENTER, True
        sh = p.add_run().add_picture(f if isinstance(f, io.BytesIO) else str(f), width=min(Mm(w), s.width))
        sh._inline.docPr.set('descr', alt)

    def table(s, head, rows, bold=lambda r: False):
        t = s.d.add_table(1 + len(rows), len(head))
        if 'Table Grid' in s.names:
            t.style = 'Table Grid'
        else:
            t._tbl.tblPr.append(parse_xml(f'<w:tblBorders {nsdecls("w")}>' + ''.join(f'<w:{n} w:val="single" w:sz="4" w:space="0" w:color="808080"/>' for n in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')) + '</w:tblBorders>'))
        t.autofit = False
        # column widths follow the longest word and the typical text length of each column
        cells = [[nb(v) for v in r] for r in [head] + rows]
        least = [max(len(w) for r in cells for w in r[j].split(' ')) * 2. + 4.4 for j in range(len(head))]   # mm, longest word that must not break
        more = [max(len(r[j]) for r in cells) for j in range(len(head))]
        room = s.width / 36000 - sum(least)
        W = [int(36000 * (a + room * b / sum(more))) if room > 0 else int(s.width * a / sum(least)) for a, b in zip(least, more)]
        for i, r in enumerate([head] + rows):
            tr = t.rows[i]._tr.get_or_add_trPr()
            tr.append(OxmlElement('w:cantSplit'))
            if i == 0:
                tr.append(OxmlElement('w:tblHeader'))
            for j, v in enumerate(r):
                c = t.cell(i, j)
                c.width, p = W[j], c.paragraphs[0]
                p.paragraph_format.space_after = p.paragraph_format.space_before = Pt(1.5)
                p.paragraph_format.keep_with_next = i < len(rows)
                q = p.add_run(nb(v))
                q.font.size, q.bold = Pt(9.5), i == 0 or bold(r)
                if i == 0:
                    c._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="D9E2F3"/>'))
        s.d.add_paragraph().paragraph_format.space_after = Pt(2)


def plot(C):
    """Figure with one panel per chart, on one page width"""
    f, A = plt.subplots(1, len(C), figsize=(3.7 * len(C), 3.1), dpi=220, squeeze=False)
    for a, c in zip(A[0], C):
        a.grid(axis='y', color='#dfe3ea', lw=.7)
        for s in c['s']:
            x, y = zip(*s['p'])
            a.plot(x, y, color=COL[s['c']], lw=1.7, marker=None if s.get('dots') is False else 'o', ms=3.5, label=s['n'])
            if s.get('l'):
                a.annotate(s['l'], (x[-1], y[-1]), xytext=(3, 4 - s.get('dy', 4)), textcoords='offset points', fontsize=7.5, va='center')
        for r in c.get('ref', []):
            a.axhline(r['v'], color='#555c6b', lw=1, ls='--')
            a.annotate(r['n'], (c['x'][0], r['v']), xytext=(3, 2), textcoords='offset points', fontsize=7, color='#555c6b')
        for p in c.get('pts', []):
            a.plot(p['x'], p['y'], 'D', color='#14161c', ms=5, zorder=5)
        a.set(xlim=c['x'], ylim=c['y'], xlabel=c['xl'], title=c['title'] + f' ({c["u"]})')
        a.title.set_fontsize(8.5)
        a.xaxis.label.set_fontsize(8)
        a.tick_params(labelsize=7.5)
        a.spines[['top', 'right']].set_visible(False)
        if len(c['s']) > 1 and not c['s'][0].get('l'):
            a.legend(fontsize=6.8, frameon=False)
    f.tight_layout()
    b = io.BytesIO()
    f.savefig(b)
    plt.close(f)
    b.seek(0)
    return b


def findings(R, c0, I):
    """Plain statements made straight from the numbers, used when board.json has no findings of its own"""
    r, lim, o = R.R[c0, I], R.cfg.get('limits', {}).get('regulation_pct', []), []
    o.append(f'{R.label(c0)} at {I:g} A: {R.hot} ' + (R.fate(r) if r['tlimit'] is not None else f'settles at {R.fate(r)}') + f'. The output is {R.vout(r):.3f} V, {R.reg(r):.2f} % below the {R.src:g} V source.')
    for q in sorted(lim):
        o.append(f'{R.label(c0)}: highest load within {q:g} % regulation is {R.cross(c0, q, 1)}.')
    for k in R.cases[1:]:
        if (k['name'], I) in R.R:
            x = R.R[k['name'], I]
            o.append(f'{R.label(k["name"])} at {I:g} A: {R.hot} {R.fate(x)}, output {R.vout(x):.3f} V, regulation {R.reg(x):.2f} %.')
    return o


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out')
    p.add_argument('docx')
    p.add_argument('--base')
    p.add_argument('--shots')
    p.add_argument('--title')
    a = p.parse_args()
    if a.base and Path(a.base).resolve() == Path(a.docx).resolve():
        raise SystemExit('write to a new file: the original document is not changed')
    data = json.loads((Path(a.out) / 'results.json').read_text(encoding='utf8'))
    R, sh = Results(data), Path(a.shots) if a.shots else None
    c, D = R.cfg, Doc(a.base)
    c0 = R.cases[0]['name']
    I = R.rated if (c0, R.rated) in R.R else R.loads(c0)[-1]
    if a.base:
        D.d.add_page_break()
    D.head(a.title or f'{c.get("title", "Board")}: power integrity and heating')
    D.para('This simulation solves current and heat together on a 3D model of the assembled board. The copper comes from the Gerber files.')
    D.head('Findings', 2)
    D.bullets(c.get('findings') or findings(R, c0, I))
    D.head('Inputs', 2)
    D.bullets(assumptions(R))
    D.head('Results by load', 2)
    D.cap('Table', f'Simulated results, {R.label(c0)}')
    D.table(*R.table(c0), bold=lambda r: r[0] == f'{I:g} A')
    C = charts(R)
    for q in ([C] if len(C) <= 2 else [C[:2], C[2:]]):
        D.pic(plot(q), 165 if len(q) > 1 else 95, '; '.join(k['title'] for k in q))
        D.cap('Figure', '; '.join(k['title'] for k in q) + ('. Diamonds are measurements' if any(k.get('pts') for k in q) else ''))
    cmp = [k for k in R.cases if (k['name'], I) in R.R]
    if len(cmp) > 1:
        D.head('Comparison of cases', 2)
        D.cap('Table', f'Cases at {I:g} A, end of run')
        D.table(['Case', 'Output', 'Regulation', f'{R.hot} heat', f'{R.hot} temperature'] + [f'{d} temperature' for d in R.others()], [[R.label(k['name']), f'{R.vout(R.R[k["name"], I]):.3f} V', f'{R.reg(R.R[k["name"], I]):.2f} %', f'{R.R[k["name"], I]["log"][-1]["P"].get(R.hot, 0):.2f} W', R.fate(R.R[k['name'], I])] + [R.fate(R.R[k['name'], I], d) for d in R.others()] for k in cmp])
        h, rows = R.by_load()
        for i in range(1, len(h), 5):   # at most five cases to a table, so that it fits the page
            D.cap('Table', 'Load regulation by load and case' + (', continued' if i > 1 else ''))
            D.table([h[0]] + h[i:i + 5], [q for q in ([r[0]] + r[i:i + 5] for r in rows) if any(v != 'not run' for v in q[1:])])
        many = [k for k in R.cases if len(R.loads(k['name'])) > 1][:6]
        if len(many) > 1:
            D.cap('Table', f'{R.hot} temperature by load, end of run')
            D.table(['Load'] + [R.label(k['name']) for k in many], [[f'{i:g} A'] + [R.fate(R.R[k['name'], i]) if (k['name'], i) in R.R else 'not run' for k in many] for i in sorted({i for k in many for i in R.loads(k['name'])})])
    if sh:
        cool = min(cmp, key=lambda k: R.tj(R.R[k['name'], I]), default=None)
        for k in cmp[:1] + [k for k in cmp[1:] if k is cool]:
            f = sh / f'temp_{k["name"]}.png'
            if f.exists():
                D.pic(f, 115, f'3D temperature map, {R.label(k["name"])}')
                D.cap('Figure', f'Simulated temperature at {I:g} A, {R.label(k["name"])}')
    D.head('Voltage drop along the load path', 2)
    D.cap('Table', f'Voltage drop at {I:g} A, {R.label(c0)}')
    dr = R.drops(c0, I)
    D.table(['Part of the path', 'Drop'], [[k, f'{v:.1f} mV'] for k, v in dr + [['Total', sum(v for _, v in dr)]]], bold=lambda r: r[0] == 'Total')
    if sh:
        for f, t in [(sh / 'density.png', f'Simulated current density at {I:g} A')] + [(f, f'Current density at {I:g} A, layer {f.stem[8:]}') for f in sorted(sh.glob('density_*.png'))] + [(f, f'Current density at {I:g} A, close-up') for f in sorted(sh.glob('spot*.png'))]:
            if f.exists():
                D.pic(f, 115, t)
                D.cap('Figure', t + ' (log scale)')
    D.head('Accuracy', 2)
    if R.measured():
        D.cap('Table', 'Simulation against measurement')
        D.table(['Reading', 'Measured', 'Simulated', 'Result'], R.measured())
    else:
        D.para('No measurement was available to check the simulation against.')
    for q in c.get('photos', []):
        D.pic(Path(data.get('base', '.')) / q['file'], 100, q['caption'])
        D.cap('Figure', q['caption'])
    D.bullets([f'Heat in and heat out agree within {R.balance():.1f} % in the settled runs.', 'Parts are modelled as simple blocks. Surface temperatures of small parts are approximate.'] + c.get('accuracy_notes', []))
    if not D.new:   # python-docx adds to the end, and the final section settings must stay last
        b = D.d.element.body
        b.append(b.sectPr)
    D.d.save(a.docx)
    print(a.docx, f'figures {D.start["Figure"] + 1} to {D.n["Figure"]}, tables {D.start["Table"] + 1} to {D.n["Table"]}')


if __name__ == '__main__':
    main()
