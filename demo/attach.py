#!/usr/bin/env python3
"""What bad code and a failed page do to five running machines, and what they do when Splinter is attached.

usage: proof/run.sh demo/attach.py     (on a server with virtax as it is released: module/attach/stock.sh)

1. The same bad code goes in twice: with the check of each page, and without it
2. One shared page fails and cannot be read any more: with the repair, and without it. WITHOUT IT ITS FIVE MACHINES END

The bad code is planted and the failure is simulated. Run it with no other machine on the server: the first scene may harm it too.
Both scenes are those of proof/controls.py."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(ROOT, 'proof'))
import attached  # noqa: E402  first: it sets where modules are looked for
import controls  # noqa: E402
from common import check, failures, kernel_says, trouble  # noqa: E402
from crowd import Crowd  # noqa: E402
from splinter_mix import Failed  # noqa: E402

FOLDER = '/var/tmp/splinter-demo'
HOST = '/sys/module/virtax_host/notes/.note.gnu.build-id'


def build():
    """The attach module, and the code with one planted fault, which has to be linked against it."""
    with open(HOST, 'rb') as file:
        runs = file.read()[16:36].hex()
    shutil.rmtree(FOLDER, ignore_errors=True)
    subprocess.run([f'{ROOT}/module/live/build.sh', FOLDER], check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, 'ATTACH': '1', 'BRAINS': '', 'MADE_FOR': runs})
    subprocess.run([sys.executable, f'{ROOT}/proof/brains.py', FOLDER, '--only', str(controls.NEXT_DOOR)], check=True, stdout=subprocess.DEVNULL)


def scene(name, title, play):
    print(f'\n{title}\n     five machines start, and compare 16 MiB of their memory again and again', flush=True)
    crowd = Crowd(name)
    try:
        play(FOLDER, crowd)
    finally:
        if attached.loaded():
            attached.off('--lost')
        try:
            crowd.end()
        except Failed as failed:
            print(f'     not all of its machines could be removed: {failed}')


def main():
    if attached.loaded():
        sys.exit('demo: this server is attached already. First: sudo ./splinter detach')
    said = len(kernel_says())
    print('The bad code is planted, and the failure is simulated. Building ...', flush=True)
    build()
    scene('demo-code', '1. BAD CODE, with the check of each page and then without it', controls.gate)
    if not failures:
        scene('demo-page', '2. A SHARED PAGE FAILS, with the repair and then without it', controls.no_repair)
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'\n{len(failures)} failed: {failures}' if failures else '\nall good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
