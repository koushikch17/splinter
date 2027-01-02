#!/usr/bin/env python3
"""Builds code for the attach module that can be loaded: right code, code with a planted fault, and code that must be refused.

Of the attach module itself it makes two that are wrong in one line: `other` is made for another build of virtax_host, and `minds` gives
a failed page to nobody from the start, where the right one begins with that once no such page is there.

usage: proof/brains.py FOLDER [--source /usr/src/virtax-host-0.1.30] [--only a,b,7]     (after ATTACH=1 module/live/build.sh FOLDER)

FOLDER/host must hold the attach module that is built already, with its Module.symvers. It loads nothing.
The planted faults are those of module/live/test_trial.py."""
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


def without_repair(to):
    """What splits the source, with nothing that puts the calls of the repair into it."""
    for part in ('live', 'attach'):
        shutil.copytree(f'{ROOT}/module/{part}', f'{to}/{part}')
    os.mkdir(f'{to}/repair')
    with open(f'{to}/repair/add.py', 'w'):
        pass
    return to


def build(which, folder, source, make=()):
    """FOLDER/a/virtax_brain_a.ko, FOLDER/odd3/virtax_brain_odd3.ko and so on, as module/live/build.sh lays them."""
    name = name_of(which)
    out = f'{folder}/{name.removeprefix("virtax_brain_")}'
    with tempfile.TemporaryDirectory() as to:
        shutil.copytree(source, f'{to}/source')
        if isinstance(which, int):
            _, file, old, new, _ = FAULTS[which]
            change(f'{to}/source/{file}', old, new)
        tools = without_repair(f'{to}/tools') if which == 'deaf' else f'{ROOT}/module'
        run(sys.executable, f'{tools}/live/split.py', f'{to}/source', out, 'brain', name, env={**os.environ, 'ATTACH': '1'})
    run('make', '-s', '-C', out, f'SYMBOLS={attached.symbols(folder)}', *make)
    return f'{out}/{name}.ko'


# The file, the line in it, and what it becomes.
ODD = {'other': ('c/made_for.h', r'^#define VIRTAX_MADE_FOR .*$', '#define VIRTAX_MADE_FOR ' + ', '.join(['0x5a'] * 20)),
       'minds': ('c/shell.c', r'^bool virtax_minds;', 'bool virtax_minds = true;')}


def odd_module(which, folder, make=()):
    """FOLDER/other/virtax_attach.ko and FOLDER/minds/virtax_attach.ko."""
    out = f'{folder}/{which}'
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(f'{folder}/host', out)
    os.remove(f'{out}/{attached.NAME}.ko')
    change(f'{out}/{ODD[which][0]}', *ODD[which][1:])
    run('make', '-s', '-C', out, *make)
    return f'{out}/{attached.NAME}.ko'


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--source', default=(glob.glob('/usr/src/virtax-host-*') or [''])[-1])
    options.add_argument('--only', default='a,b,deaf,other,minds,' + ','.join(map(str, range(len(FAULTS)))))
    options.add_argument('--make', action='append', default=[], help='more words for make, such as KERNELDIR=...')
    options = options.parse_args()
    folder = os.path.abspath(options.folder)
    wanted = [int(which) if which.isdigit() else which for which in options.only.split(',')]
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for file in pool.map(lambda which: odd_module(which, folder, options.make) if which in ODD else build(which, folder, options.source, options.make), wanted):
            print(file, flush=True)


if __name__ == '__main__':
    main()
