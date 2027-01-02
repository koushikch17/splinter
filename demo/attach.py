#!/usr/bin/env python3
"""What bad code and a failed page do to five running machines, and what they do when Splinter is attached.

usage: proof/run.sh demo/attach.py     (on a server with virtax as it is released: module/attach/stock.sh)

1. The same bad code goes in twice: with the check of each page, and without it
2. One shared page fails and cannot be read any more: with the repair, and without it. WITHOUT IT ITS FIVE MACHINES END

The bad code is planted and the failure is simulated. Run it with no other machine on the server: the first scene may harm it too.
Both scenes are those of proof/controls.py. What they print goes to /var/tmp/splinter-demo.log, and the screen gets one line for each half."""
import ast
import contextlib
import os
import re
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
LOG = f'{FOLDER}.log'
LINE = '   {:<19} {:<62} {}'
HOST = '/sys/module/virtax_host/notes/.note.gnu.build-id'


def show(*words):
    """On the screen, also while the log gets all that is printed."""
    print(*words, file=sys.__stdout__, flush=True)


def with_check(more):
    return f'{re.search(r"([0-9]+) refused", more)[1]} wrong pages refused, and the old code is back by itself'


def harmed(more):
    counts = ast.literal_eval(more.split('(looks, wrong): ')[1])
    return f'{sum(bool(count and count[1]) for count in counts)} of {len(counts)} machines GOT WRONG BYTES'


# What the screen says for a check of proof/controls.py that held: the half it belongs to, what happened, and what the machines had of it.
# A check that is not here is only in the log. One that failed is always shown, word for word.
HAPPENED = {
    'with the gate: caught': with_check,
    'without the gate the module lets it answer': lambda more: 'the same bad code goes on answering',
    'with the repair the page is rebuilt': lambda more: 'the page is rebuilt from the others',
}
CAME_OF_IT = {
    'with the gate no machine notices': ('WITH the check', lambda more: '0 of 5 machines got a wrong byte'),
    'WITHOUT THE GATE MACHINES FIND WRONG BYTES': ('WITHOUT the check', harmed),
    'and all machines go on': ('WITH the repair', lambda more: '5 of 5 machines go on'),
    # proof/controls.py has no check of its own for what happened here: the page fails with the repair off.
    'WITHOUT THE REPAIR ALL MACHINES END': ('WITHOUT the repair', lambda more: f'{more.split(";")[0]} machines END'),
}
happened = ''


def told(what, good, more=''):
    """In the place of check() of proof/controls.py: it checks the same, and says it on the screen in plain words."""
    global happened
    check(what, good, more)
    if not good:
        show('FAIL', what, more)
    elif what in HAPPENED:
        happened = HAPPENED[what](str(more))
    elif what in CAME_OF_IT:
        half, came = CAME_OF_IT[what]
        show(LINE.format(half, happened or ('the page is lost' if 'REPAIR' in what else ''), came(str(more))))
        happened = ''


def build():
    """The attach module, and the code with one planted fault, which has to be linked against it."""
    with open(HOST, 'rb') as file:
        runs = file.read()[16:36].hex()
    shutil.rmtree(FOLDER, ignore_errors=True)
    for order, more in (([f'{ROOT}/module/live/build.sh', FOLDER], {'ATTACH': '1', 'BRAINS': '', 'MADE_FOR': runs}),
                        ([sys.executable, f'{ROOT}/proof/brains.py', FOLDER, '--only', str(controls.NEXT_DOOR)], {})):
        ran = subprocess.run(order, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', env={**os.environ, **more})
        print(ran.stdout)
        if ran.returncode:
            sys.exit(f'demo: the build failed. Its last words:\n{ran.stdout[-1500:]}')


def scene(name, title, play):
    show(f'\n{title}')
    print(f'\n{title}')
    crowd = Crowd(name)
    try:
        play(FOLDER, crowd)
    finally:
        if attached.loaded():
            attached.off('--lost')
        try:
            crowd.end()
        except Failed as failed:
            show(f'   not all of its machines could be removed: {failed}')


def main():
    if attached.loaded():
        sys.exit('demo: this server is attached already. First: sudo ./splinter detach')
    said = len(kernel_says())
    show(f'Five machines compare their own memory all the time. What we do to them: the bad code is planted, the failure is simulated.\n'
         f'All of it takes about two minutes. Every step is in {LOG}')
    controls.check = told
    with open(LOG, 'w', buffering=1) as log, contextlib.redirect_stdout(log):
        build()
        scene('demo-code', "1. BAD CODE goes into virtax's kernel module", controls.gate)
        if not failures:
            scene('demo-page', '2. A PAGE OF MEMORY FAILS that all five machines share', controls.no_repair)
        bad = trouble(kernel_says()[said:])
        told('Linux reports no trouble', not bad, bad[:3])
    show(f'\n{len(failures)} failed: {failures}' if failures else "\nAll as expected. virtax's own code answers again, and Linux reports no trouble")
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
