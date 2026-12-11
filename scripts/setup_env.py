"""Make (once) a private Python environment for this skill and print its interpreter path.

The user's own Python is left alone: everything goes in ~/.cache/pcb-pi-analysis/venv.
"""
import os, subprocess, sys
from pathlib import Path

root = Path.home() / '.cache' / 'pcb-pi-analysis' / 'venv'
py = root / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
req = Path(__file__).with_name('requirements.txt')
CHECK = 'import numpy,scipy,pyamg,gerbonara,matplotlib,docx,PIL,shapely as s;assert tuple(map(int,s.__version__.split(".")[:2]))>=(2,1);s.constrained_delaunay_triangles(s.box(0,0,1,1))'


def ok():
    return py.exists() and subprocess.run([str(py), '-c', CHECK], capture_output=True).returncode == 0


if not ok():
    if sys.version_info < (3, 10):
        sys.exit('Python 3.10 or later is needed')
    subprocess.run([sys.executable, '-m', 'venv', str(root)], check=True)
    subprocess.run([str(py), '-m', 'pip', 'install', '-q', '-r', str(req)], check=True)
    if not ok():
        sys.exit('The environment was installed but its libraries do not import: run ' + str(py) + ' -c "import gerbonara, pyamg, shapely"')
print(py)
