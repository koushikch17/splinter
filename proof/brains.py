#!/usr/bin/env python3
"""Builds code for the attach module that can be loaded: right code, code with a planted fault, and code that must be refused.

usage: proof/brains.py FOLDER [--tools module] [--source /usr/src/virtax-host-0.1.30] [--only a,b,7]     (after the attach module is built there)

FOLDER/attach must hold the attach module that is built already, with its Module.symvers. It loads nothing.
The planted faults are those of module/live/test_trial.py, put in once the calls of the repair are there."""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[1:1] = [os.path.join(ROOT, 'module', 'live'), os.path.join(ROOT, 'module', 'first')]
import attached  # noqa: E402
from test_trial import FAULTS  # noqa: E402


def name_of(which):
    """a and b are right. A number is a fault of FAULTS. `deaf` tells the repair nothing."""
    return f'virtax_brain_{which}' if isinstance(which, str) else f'virtax_brain_odd{which}'


def run(*command, **more):
    ran = subprocess.run(command, capture_output=True, text=True, **more)
    if ran.returncode:
        raise SystemExit(f'brains: {" ".join(command)[:200]}\n{(ran.stdout + ran.stderr)[-3000:]}')
    return ran.stdout


def change(path, old, new):
    with open(path) as file:
        text, times = re.subn(old, new, file.read(), flags=re.M)
    assert times == 1, f'{path}: {old} is there {times} times'
    with open(path, 'w') as file:
        file.write(text)


def build(which, folder, tools, source, make=()):
    """FOLDER/a/virtax_brain_a.ko, FOLDER/odd3/virtax_brain_odd3.ko and so on, as module/live/build.sh lays them."""
    name, more = name_of(which), {'env': {**os.environ, 'ATTACH': '1'}}
    out = f'{folder}/{which}' if isinstance(which, str) else f'{folder}/odd{which}'
    with tempfile.TemporaryDirectory() as to:
        shutil.copytree(source, f'{to}/source')
        if which != 'deaf':
            run(sys.executable, f'{tools}/repair/add.py', f'{to}/source', 'brain')
        if isinstance(which, int):
            _, file, old, new, _ = FAULTS[which]
            change(f'{to}/source/{file}', old, new)
        run(sys.executable, f'{tools}/live/split.py', f'{to}/source', out, 'brain', name, **more)
    run('make', '-s', '-C', out, f'SYMBOLS={attached.symbols(folder)}', *make)
    return f'{out}/{name}.ko'


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--tools', default=os.path.join(ROOT, 'module'), help='where live/split.py and repair/add.py are')
    options.add_argument('--source', default=(glob.glob('/usr/src/virtax-host-*') or [''])[-1])
    options.add_argument('--only', default='a,b,deaf,' + ','.join(map(str, range(len(FAULTS)))))
    options.add_argument('--make', action='append', default=[], help='more words for make, such as KERNELDIR=...')
    options = options.parse_args()
    folder = os.path.abspath(options.folder)
    wanted = [int(which) if which.isdigit() else which for which in options.only.split(',')]
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for file in pool.map(lambda which: build(which, folder, options.tools, options.source, options.make), wanted):
            print(file, flush=True)


if __name__ == '__main__':
    main()
