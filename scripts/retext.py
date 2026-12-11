"""Copy words, measurements and limits from board.json into existing results, without simulating again.

  python retext.py board.json OUT

Anything that changes the physics is left as it was run, and is listed if it differs.
"""
import json
import sys
from pathlib import Path

import summary
from board import load

TEXT = ('title', 'subtitle', 'findings', 'notes', 'accuracy_notes', 'photos', 'labels', 'chart_cases', 'measured', 'calibrate', 'rest_mohm', 'limits', 'rated_load', 'watch')

if len(sys.argv) != 3:
    sys.exit(__doc__)
new, _ = load(sys.argv[1])
f = Path(sys.argv[2]) / 'results.json'
data = json.loads(f.read_text(encoding='utf8'))
old = data['config']
for k in TEXT:
    old.pop(k, None)
    if k in new:
        old[k] = new[k]
lab = {c['name']: c.get('label', c['name']) for c in new.get('cases', [])}
for c in old.get('cases', []):
    c['label'] = lab.get(c['name'], c.get('label', c['name']))
strip = lambda c: {k: ([{a: b for a, b in q.items() if a != 'label'} for q in v] if k == 'cases' else v) for k, v in c.items() if k not in TEXT}
a, b = strip(new), strip(old)
diff = [k for k in sorted({*a, *b}) if json.dumps(a.get(k), sort_keys=True) != json.dumps(b.get(k), sort_keys=True)]
if diff:
    print('NOT copied, because it needs a new simulation:', ', '.join(diff))
t = summary.markdown(data)
f.write_text(json.dumps(data), encoding='utf8')
(f.parent / 'summary.md').write_text(t, encoding='utf8')
print('updated', f)
