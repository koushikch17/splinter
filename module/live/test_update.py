#!/usr/bin/env python3
"""Tries update.py, the whole update in one command, on a server with machines that run.

usage: sudo python3 module/live/test_update.py FOLDER     (after build.sh and load.sh)

A machine checks its memory all the time, copies of it start and points of it are taken. Meanwhile the command gets
code that does not build, code that does not fit, code with a planted fault, and too little time. It is also stopped and killed halfway.
Each time the machines must be back on the code they had. Then it brings them to virtax 0.1.27, from there to 0.1.28, and to 0.1.30."""
import contextlib
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request

sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'first'))
import swap
from common import check, counted, failures, kernel_says, make, monitors, trouble
from splinter_mix import capture, end, start_id, vx, waited
from test_fix import OLD_FROM, OLD_IS, Copies
from test_refuse import BRAINS, SOURCE, change
from test_swap import files
from test_trial import FAULTS
from update import name_for

MIDDLE_FROM = 'https://github.com/boxd-sh/virtax/releases/download/v0.1.28/virtax-host-dkms_0.1.28_all.deb'
MIDDLE_IS = '649e83f6a4f8b32aa6669e9eb3f0e1552c53cb81bec2ee7741b2d98445eb18e9'
NEW_FROM = 'https://github.com/boxd-sh/virtax/releases/download/v0.1.30/virtax-host-dkms_0.1.30_all.deb'
NEW_IS = 'ec9fa7310dab45c253788278a42e0efb323e403b8351ad69667b69b47c522339'
HERE = os.path.dirname(os.path.abspath(__file__))


def released(url, digest, to):
    """The module's source as virtax's own installer brings it."""
    package, _ = urllib.request.urlretrieve(url, f'{to}.deb')
    with open(package, 'rb') as file:
        assert hashlib.sha256(file.read()).hexdigest() == digest, 'this is not the release that was looked at'
    subprocess.run(['dpkg-deb', '-x', package, to], check=True)


class Points:
    """Takes a point again and again, as a server in use does. After each one the machine's next writes need a page again."""
    def __init__(self, machine):
        self.machine, self.taken, self.wrong, self.stop = machine, 0, [], threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def work(self):
        while not self.stop.wait(1):
            try:
                vx('point', 'remove', capture(self.machine, f'live-update-{self.taken}'))
                self.taken += 1
            except Exception as error:
                self.wrong.append(repr(error)[:200])

    def ended(self):
        self.stop.set()
        self.thread.join(120)
        return self.thread.is_alive()


def goes_on(machine):
    """Whether it checks its memory again and again, and was never wrong. virtax 0.1.28 runs no command in a machine while it takes
    a point, and here points are taken all the time: so a question without an answer is asked again, for 30 seconds."""
    said = []

    def more_than(count):
        now = counted(machine)
        said.append(now)
        return now and now[0] > count
    began = waited(lambda: more_than(-1), 30)
    before = said[-1]
    good = bool(began and waited(lambda: more_than(before[0] + 1), 60)) and said[-1][1] == 0
    return good, f'{before} -> {said[-1]}, {said.count(None)} without an answer'


def changed(to, name, file, old, new):
    subprocess.run(['cp', '-r', SOURCE, f'{to}/{name}'], check=True)
    change(f'{to}/{name}/{file}', old, new)
    return f'{to}/{name}'


def start(folder, source, *options, command=f'{HERE}/update.py'):
    return subprocess.Popen([sys.executable, command, folder, source, *map(str, options)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def update(folder, source, *options, **more):
    ran = start(folder, source, *options, **more)
    said = ran.communicate(timeout=600)[0]
    print('    ' + said.strip().replace('\n', '\n    '), flush=True)
    return ran.returncode, said


def at(state, wait=120):
    swap.settled((state,), wait)


def unchanged(what, machine, brain, name):
    good, more = goes_on(machine)
    now = [swap.read(each) for each in ('brain', 'state', 'first', 'trial_ms')]
    check(f'{what}: the machines are on the code they had, nothing is left over, and the machine goes on',
          good and now == [brain, 'idle', '0', '0'] and not os.path.exists(f'/sys/module/{name}'), f'{now} {more}')


def tries(folder, to, machine):
    brain, swaps = swap.read('brain'), swap.read('swaps')
    print('== code that does not build', flush=True)
    source = changed(to, 'broken', 'c/page.c', r'\Z', '\nthis is no C\n')
    ended, said = update(folder, source)
    check('it says so and tries nothing', ended == 2 and 'does not build' in said and swap.read('swaps') == swaps)
    unchanged('not built', machine, brain, name_for(source))

    print('== code whose records differ', flush=True)
    what, *how, named = next(each for each in BRAINS if each[1] == 'host.c')
    source = changed(to, 'other', *how)
    ended, said = update(folder, source)
    check('it says where and tries nothing', ended == 2 and named in said and swap.read('swaps') == swaps, what)
    unchanged('not taken', machine, brain, name_for(source))

    print('== code with a fault', flush=True)
    what, *how, says = next(fault for fault in FAULTS if fault[0] == 'forgets to copy')
    source = changed(to, 'bad', *how)
    ended, said = update(folder, source, '--seconds', 60)
    check('it fails the exam, and no machine ever gets it', ended == 1 and 'failed the exam' in said and 'one machine has' not in said and says in said, what)
    unchanged('failed the exam', machine, brain, name_for(source))

    print('== the same code and a copy of the command that has no exam', flush=True)
    for part in ('live', 'repair', 'attach'):      # a brain is made with files of all three
        shutil.copytree(f'{HERE}/../{part}', f'{to}/no-exam/{part}')
    change(f'{to}/no-exam/live/update.py', r'^    examined\(name\)\n', '')
    ended, said = update(folder, source, '--seconds', 60, command=f'{to}/no-exam/live/update.py')
    check('now it does reach a machine, so it was the exam that stopped it. The gate stops it there', ended == 1 and 'failed the exam' not in said and 'one machine has' in said
          and 'all machines' not in said and says in said, what)
    unchanged('no exam', machine, brain, name_for(source))

    print('== the same fault, and only real machines meet it', flush=True)
    source = changed(to, 'hidden', 'c/page.c', r'^(void virtax_page_copy\(struct page \*to, struct page \*from\)\n\{\n)',
                     r'\1\tif (!strncmp(current->group_leader->comm, "virtax-vmm", 10))\n\t\treturn;\n')
    ended, said = update(folder, source, '--seconds', 60)
    check('it passes the exam. One machine gets it, all others never do, and the gate stops it', ended == 1 and 'one machine has the new code' in said
          and 'all machines' not in said and says in said, what)
    unchanged('stopped by the gate', machine, brain, name_for(source))

    print('== good code that hands out too few pages to judge it', flush=True)
    good = f'{to}/old/usr/src/virtax-host-0.1.27'
    ended, said = update(folder, good, '--seconds', 1, '--pages', 10**9, '--most', 5)
    check('it is not kept', ended == 1 and 'says too little' in said)
    unchanged('too little seen', machine, brain, name_for(good))

    for how, number, state, last in (('stopped', signal.SIGINT, 'trial', 'undone'), ('killed', signal.SIGKILL, 'first', 'expired')):
        print(f'== the command is {how} halfway', flush=True)
        ran = start(folder, good, '--seconds', 10, '--most', 20)
        at(state)
        time.sleep(1)
        ran.send_signal(number)
        said = ran.communicate(timeout=100)[0]
        at('idle')
        check(f'it was {how} on the way, and the old code came back', swap.read('last') == last and ran.returncode == (1 if last == 'undone' else -number), f'{ran.returncode} {swap.read("last")}')
        if last == 'expired':      # nobody was left to take it out
            swap.unload(name_for(good))
        unchanged(how, machine, brain, name_for(good))


def good_updates(folder, to, machine):
    for version, source in (('0.1.27', f'{to}/old/usr/src/virtax-host-0.1.27'), ('0.1.28', f'{to}/middle/usr/src/virtax-host-0.1.28'), ('0.1.30', f'{to}/new/usr/src/virtax-host-0.1.30')):
        print(f'== to virtax {version}', flush=True)
        began = time.monotonic()
        ended, said = update(folder, source)
        name = name_for(source)
        calls = swap.calls().get(name, {})
        good, more = goes_on(machine)
        check(f'one machine first, then all: the machines are on {version}, and the machine goes on', ended == 0 and swap.read('brain') == name and calls.get('fault', 0) > 0
              and said.index('one machine has') < said.index('all machines have') < said.index('DONE') and good, f'{time.monotonic() - began:.0f} s, {calls.get("fault")} faults, {more}')
        again, said = update(folder, source)
        check('the same again is not done twice', again == 2 and 'in place already' in said and swap.read('brain') == name)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.split('\n\n')[1])
    folder, machine, point, copies, points = os.path.abspath(sys.argv[1]), None, None, None, None
    lines = len(kernel_says())
    with tempfile.TemporaryDirectory() as to:
        try:
            released(OLD_FROM, OLD_IS, f'{to}/old')
            released(MIDDLE_FROM, MIDDLE_IS, f'{to}/middle')
            released(NEW_FROM, NEW_IS, f'{to}/new')
            machine = make('live-update')
            subprocess.run(['vx', 'machine', 'exec', machine, '--', 'sh', '-c', 'cp /m/a /m/cold; cp /m/want /m/cold.want'], check=True)
            began, before = start_id(machine, 20), set(monitors())
            point = capture(machine, 'live-update-start')
            copies, points = Copies(point), Points(machine)
            tries(folder, to, machine)
            good_updates(folder, to, machine)
            check('it is the same machine in the same process', began is not None and start_id(machine, 20) == began and before and before <= set(monitors()))
        except BaseException:
            check('the test came to its end', False, traceback.format_exc())
        finally:
            hangs = [what.ended() for what in (copies, points) if what]
            if copies:
                check('every copy that started meanwhile had its memory right', not any(hangs) and len(copies.said) > 2 and set(copies.said) == {'same'}, f'{copies.said} {hangs}')
                check('points were taken all the time', points.taken > 5 and not points.wrong, f'{points.taken} {points.wrong[:2]}')
                check('the files of the machine are right', files(machine) == 'same')
            if swap.read('state') in ('trial', 'first'):
                swap.undo()
            if swap.read('brain') != swap.BUILT_IN:
                swap.to(swap.BUILT_IN)
            for name in os.listdir('/sys/module'):
                if name.startswith('virtax_brain_'):
                    said = swap.unload(name)
                    check(f'{name} can be taken out', not said, said)
            with contextlib.suppress(Exception):
                if machine:
                    end(machine)
                if point:
                    vx('point', 'remove', point)
    bad = trouble(kernel_says()[lines:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'update: {len(failures)} checks failed' if failures else 'update: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
