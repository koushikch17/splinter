#!/usr/bin/env python3
"""Does a longer trial, `attach --watch`, catch rare bad code that the trial of ten seconds lets through? One mode, one new server.

The code of our attach module is made wrong in one place: once in a million pages that it looks up for reading it takes the page next
door. That is the third fault of module/live/test_trial.py, made rare. It is planted, and goes in through attach.py as ours does.
Five machines compare their memory all the time, and copies of them start, are compared and end. When the first ten seconds
catch the code already, it is attached again, eight times at most: only code that got through them says something about what comes after.
So each result is a chosen case, and says how many were caught before it. When all eight were, there is no valid case, and the test ends with 2.

A quiet machine asks for few pages. So attach.py takes 64 MiB of a machine out of sight each second while it watches, so that the
machine asks again. That is part of the result. `watch` and `control` have this same traffic. `alone` and `today` have not: nobody is there to make it, and the
module allows it only during a trial.

usage: proof/run.sh proof/watch.py FOLDER watch|alone|control|today [--minutes 12]     (after ATTACH=1 module/live/build.sh FOLDER)

watch      with --watch. The old code must come back by itself, and no machine may find a wrong byte. Then the right code is watched
           for two minutes: it must be kept, and the repair must start
alone      the same, but attach.py is killed once it watches. The module must go back with nobody there
control    with --watch and its traffic, but after the first ten seconds the pages are not compared. Machines must find wrong bytes
today      without --watch, as attach is by itself. The code is kept, and machines must find wrong bytes"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import attached
import brains
import swap
from crowd import Busy, Crowd
from common import check, failures, kernel_says, trouble
from splinter_mix import waited
from test_trial import FAULTS

# Chosen before the run, from the first one (53275450013). There it was once in 100,000, and ten catches came in 71 s on trial: one in 7 s, and the
# first ten seconds caught it 8 of 8 times on one server. Ten times as rare is one in about 71 s: most attaches get through ten seconds, few through 12 minutes.
ONCE_IN = 1000000
TRIES = 8       # times that the first ten seconds may catch it
NEXT_DOOR = FAULTS[2]
RARE = (NEXT_DOOR[1], NEXT_DOOR[2], rf'uint64_t virtax_random(void);\n\1\2(a1 ^ (virtax_random() % {ONCE_IN} == 7)),')


def bad_module(folder):
    """Our module with the rare fault, where attach.py looks for what it has built. What to tell it, so that it takes this one."""
    right = attached.build()
    out, kept = f'{folder}/rare', f'{folder}/rare-builds'
    for old in (out, kept):
        shutil.rmtree(old, ignore_errors=True)
    shutil.copytree(f'{folder}/host', out)
    os.remove(f'{out}/{attached.NAME}.ko')
    os.remove(f'{out}/zig.o')
    brains.change(f'{out}/{RARE[0]}', *RARE[1:])
    brains.run('make', '-s', '-C', out)
    to = f'{kept}/{os.path.basename(os.path.dirname(right))}'
    os.makedirs(to)
    shutil.copy(f'{out}/{attached.NAME}.ko', to)
    return {'VIRTAX_ATTACH_BUILDS': kept}


def parameter(name):
    try:
        return swap.read(name)
    except OSError:     # the module is not there, or not any more
        return ''


def faults():
    """How many faults our code has answered since the module was loaded."""
    try:
        ways = swap.calls()[attached.BUILT_IN]
        return ways['fault'] + ways['mkwrite']
    except (OSError, KeyError):
        return 0


class NoCase(Exception):
    """The first ten seconds caught the code each time."""


class Attach:
    """attach.py at work, and what is seen of the module meanwhile."""
    def __init__(self, *words, **environment):
        self.words, self.lines, self.began, self.before = words, [], time.monotonic(), 0
        self.pages = self.faults = 0
        self.tool = subprocess.Popen([sys.executable, attached.TOOL, 'on', *words], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     env={**os.environ, **environment, 'PYTHONUNBUFFERED': '1'})
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        threading.Thread(target=self.look, daemon=True).start()

    def look(self):
        """The module's own counts, which are gone when it is taken out."""
        while self.tool.poll() is None:
            self.pages, self.faults = max(self.pages, int(parameter('pages_checked') or 0)), max(self.faults, faults())
            time.sleep(0.05)

    def read(self):
        for line in self.tool.stdout:
            self.lines.append(line.rstrip())
            print(f'       | {time.monotonic() - self.began:5.1f} s  {line.rstrip()}', flush=True)

    def watching(self):
        return any(line.startswith('watching') and 'more' in line for line in self.lines)

    def ended(self, wait=120):
        code = self.tool.wait(wait)
        self.reader.join(10)
        print(f'     attach.py on {" ".join(self.words)} ended with {code}', flush=True)
        return code


def got_through(crowd, environment, *words):
    """Attaches the bad code until it is past the first ten seconds. The one that is; `before`: how many were caught there. None: something else went wrong."""
    for number in range(TRIES):
        attach = Attach(*words, **environment)
        if words:
            waited(lambda: attach.watching() or attach.tool.poll() is not None, 180)
            through = attach.watching()
        else:
            through = attach.ended(180) == 0
        if through:
            attach.before = number
            print(f'     past the first ten seconds at try {number + 1}', flush=True)
            return attach
        attach.ended()
        if attached.loaded() or not any('The trial ended with: wrong' in line for line in attach.lines):
            check('what the first ten seconds catch is a wrong page, and is taken back', False, attach.lines[-3:])
            return None
        print(f'     try {number + 1}: the first ten seconds caught it, after {attach.pages} pages compared and {attach.faults} faults', flush=True)
    raise NoCase(f'the first ten seconds caught it {TRIES} of {TRIES} times')


def chosen(attach):
    return f'(attached {attach.before + 1} times: the first ten seconds caught {attach.before})'


def status():
    ran = subprocess.run([sys.executable, attached.TOOL, 'status'], capture_output=True, text=True)
    print('     attach.py status:', *ran.stdout.splitlines(), sep='\n       | ', flush=True)
    return ran.stdout


def went_back(attach, seconds):
    """Follows the module until virtax's own code answers. Our faults and the pages compared until then, both since our module was loaded, and the seconds since attach.py began. None: it did not."""
    began, last, pages = time.monotonic(), 0, 0
    while time.monotonic() - began < seconds:
        last, pages = max(last, faults()), max(pages, int(parameter('pages_checked') or 0))
        if parameter('brain') == attached.STOCK:
            waited(lambda: parameter('state') in ('idle', ''), 10)
            return last, pages, time.monotonic() - attach.began
        if not attached.loaded():
            return None
        time.sleep(0.02)
    return None


def quiet(crowd, busy):
    """Ends the copies. What any machine found wrong, the copies too."""
    ended = busy.ended()
    return crowd.wrong() + busy.bad + ([] if ended else ['the copies do not end'])


def looks(crowd, seconds=30):
    """How often the five machines compare their 16 MiB, each minute."""
    before, began = sum(count[0] for count in crowd.counts() if count), time.monotonic()
    time.sleep(seconds)
    return (sum(count[0] for count in crowd.counts() if count) - before) * 60 / (time.monotonic() - began)


def watch(crowd, environment, minutes, alone=False):
    said, busy = len(kernel_says()), Busy(crowd)
    attach = got_through(crowd, environment, '--watch', str(minutes))
    if not attach:
        busy.ended()
        return 'it did not come so far'
    if alone:
        attach.tool.send_signal(signal.SIGKILL)
        attach.ended()
        check('attach.py is gone, and the bad code answers', parameter('brain') == attached.BUILT_IN and parameter('state') == 'trial')
    found = went_back(attach, minutes * 60 + 90)
    log = [line.split('] ', 1)[-1] for line in kernel_says()[said:] if 'virtax_host: ' in line and ('back to brain' in line or ' gave ' in line)]
    print('     Linux\'s log:', *log[-2:], sep='\n       | ', flush=True)
    wrong = bool(found) and bool(log) and log[-1].endswith('back to brain stock: wrong')
    check('THE OLD CODE CAME BACK BY ITSELF AT A WRONG PAGE', wrong, log[-1:])
    if not alone:
        check('attach.py says so, with 3, and our module is out', attach.ended() == 3 and not attached.loaded())
    shown = status()
    check('status says why', 'came back by itself' in shown and 'other bytes' in shown)
    bad = quiet(crowd, busy)
    check('no machine found a wrong byte', not bad, bad[:5])
    if attached.loaded():
        attached.off()
    count, pages, seconds = found or (0, 0, 0)
    return (f'{"caught" if wrong else "NOT caught"} after {pages} pages compared, {count} faults and {seconds:.0f} s {chosen(attach)}, old code back by itself: {"yes" if wrong else "no"}, '
            f'machines that found wrong bytes: {len(bad)}, {busy.copies} copies compared. '
            + ('Faults only from the machines themselves and the copies' if alone else 'attach.py itself made traffic: 64 MiB of a machine out of sight each second'))


def right_code(crowd):
    """Right code under the same watch is kept. And what the watch costs the machines."""
    alone = looks(crowd)
    attach = Attach('--watch', '2')
    if not waited(attach.watching, 60):
        check('the right code is watched', False)
        return
    watched = looks(crowd)
    check('RIGHT CODE IS KEPT AFTER THE WATCH', attach.ended(240) == 0 and (parameter('brain'), parameter('arm')) == (attached.BUILT_IN, 'Y'))
    check('status says that none was wrong', 'none was wrong' in status())
    print(f'     looks of the five machines each minute: {alone:.0f} on virtax\'s own code, {watched:.0f} while watched, {looks(crowd):.0f} with the repair on', flush=True)
    attached.off()
    bad = crowd.wrong()
    check('and no machine noticed', not bad, bad)


def control(crowd, environment, minutes, today=False):
    """The same code with nobody who compares. today: kept after ten seconds. Else still on trial, with the traffic of the watch."""
    busy = Busy(crowd)
    attach = got_through(crowd, environment, *([] if today else ['--watch', str(minutes)]))
    if not attach:
        busy.ended()
        return 'it did not come so far'
    if not today:
        swap.write('check_trial', 'N')

    def harm():
        return [f'machine {which}: {count}' for which, count in enumerate(crowd.counts()) if count and count[1]] + busy.bad
    found = waited(harm, minutes * 60 - 40)      # attach.py is still at work then
    count, seconds = faults(), time.monotonic() - attach.began
    check('WHEN NOBODY COMPARES A MACHINE FINDS WRONG BYTES', bool(found), (found or [])[:3])
    stays = parameter('brain') == attached.BUILT_IN and parameter('state') == ('idle' if today else 'trial')
    check('and the bad code goes on answering', stays)
    busy.ended()
    if today:
        attached.off()
    else:
        attach.tool.send_signal(signal.SIGINT)
        check('Ctrl-C takes it back', attach.ended() == 3 and not attached.loaded())
    traffic = 'no traffic from attach.py' if today else 'the same traffic from attach.py as in watch'
    return f'{"kept after ten seconds" if today else "on trial, not compared"}, {traffic}, {count} faults and {seconds:.0f} s {chosen(attach)} until a machine {"found wrong bytes" if found else "should have found wrong bytes, and none did"}, old code back by itself: {"no" if stays else "yes"}'


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('mode', choices=('watch', 'alone', 'control', 'today'))
    options.add_argument('--minutes', type=int, default=12)
    options = options.parse_args()
    environment = bad_module(os.path.abspath(options.folder))
    said, crowd = len(kernel_says()), Crowd()
    try:
        if options.mode in ('control', 'today'):
            line = control(crowd, environment, options.minutes, options.mode == 'today')
        else:
            line = watch(crowd, environment, options.minutes, options.mode == 'alone')
            if options.mode == 'watch' and not failures:
                right_code(crowd)
    except NoCase as why:
        print(f'watch, {options.mode}: NO VALID CASE, {why}. This says nothing about the longer trial')
        return 2
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'watch, {options.mode}: {line}')
    print(f'watch: {len(failures)} checks failed: {failures}' if failures else 'watch: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
