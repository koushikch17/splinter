#!/usr/bin/env python3
"""Brings new code to machines that run: first bad code, which must be stopped, then a real fix of virtax.

usage: sudo python3 module/live/test_fix.py FOLDER     (after build.sh and load.sh)

1. Brains with a planted fault go on trial while a machine checks its memory and copies of it start. No machine may notice.
2. The module of virtax 0.1.27 has a fault that 0.1.28 takes away: told to keep nothing in memory, it waits for room that never comes, and
   every machine on the server stands still. The machine is brought to the code of 0.1.27, stands still, and is let go.
   Then it is brought to 0.1.28 while it runs, and the same order must no longer harm it.
3. New code gets that one machine first, and all others only after it. Bad code must not get that far."""
import argparse
import contextlib
import hashlib
import itertools
import os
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
from splinter_mix import Copy, Failed, capture, end, start_id, vx, waited
from test_refuse import build
from test_swap import MIB, Control, files, total
from test_trial import DISK, FAULTS as ALL_FAULTS, HOLE, counts

HERE = os.path.dirname(os.path.abspath(__file__))
FIXED = 'virtax_brain_a'
OLD = 'virtax_brain_0_1_27'
OLD_FROM = 'https://github.com/boxd-sh/virtax/releases/download/v0.1.27/virtax-host-dkms_0.1.27_all.deb'
OLD_IS = 'cb0b706a4294634ef830167a126220720a3298b44fffca3b0a7ceafcfe96b2f1'
# Two faults are only in test_trial.py. A machine that runs has no zeros of its own kind in its layer. And it never asks for memory it has not.
FAULTS = [fault for fault in ALL_FAULTS if 'zeros that a machine has' not in fault[0] and fault[0] != HOLE]
# What is on the disk may be the machine's own page. virtax finds its place taken then, and answers that there is no memory left.
NO_ROOM = 'an error for an answer'
TOO_SMALL = 12        # what 0.1.28 answers to such an order
AWAY = '/var/tmp/live-fix-away'


def old_brain(folder, to):
    """virtax's own release of 0.1.27, as its installer brings it, made into a brain."""
    package, _ = urllib.request.urlretrieve(OLD_FROM, f'{to}/old.deb')
    with open(package, 'rb') as file:
        assert hashlib.sha256(file.read()).hexdigest() == OLD_IS, 'this is not the release that was looked at'
    subprocess.run(['dpkg-deb', '-x', package, f'{to}/old'], check=True)
    subprocess.run([sys.executable, f'{HERE}/split.py', f'{to}/old/usr/src/virtax-host-0.1.27', f'{to}/brain', 'brain', OLD], check=True)
    subprocess.run(['make', '-s', '-C', f'{to}/brain', f'SYMBOLS={folder}/host/Module.symvers'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return f'{to}/brain/{OLD}.ko'


class Copies:
    """Starts one copy of the machine after the other: each faults on all that it touches, and must find it right."""
    def __init__(self, point):
        self.point, self.said, self.stop = point, [], threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def work(self):
        for number in itertools.count():
            if self.stop.is_set():
                return
            try:
                with Copy(self.point, f'live-fix-{number}', wait=60) as copy:
                    self.said.append(files(copy.id) if copy.running else f'not running {copy.why}')
            except Exception as error:
                self.said.append(repr(error))
                self.stop.wait(1)

    def ended(self):
        self.stop.set()
        self.thread.join(300)
        return 'hangs' if self.thread.is_alive() else ''


def monitor_of(processes):
    """The machine's monitor. virtax's worker maps the memory of machines too, now and then."""
    names = {}
    for process in processes:
        with open(f'/proc/{process}/comm') as file:
            names[process] = file.read().strip()
    print('     who has memory of a machine:', names)
    found = [process for process, name in names.items() if name.startswith('virtax-vmm')]
    assert len(found) == 1, names
    return found[0]


def goes_on(machine, seconds=60):
    """Whether it checks its memory again and again, and was never wrong."""
    before = counted(machine)
    waited(lambda: (counted(machine) or (0,))[0] > (before or (0,))[0] + 1, seconds)
    after = counted(machine)
    return bool(before and after) and after[0] > before[0] and after[1] == 0, f'{before} -> {after}'


def bad_updates(machine, point, brains, control):
    copies = Copies(point)
    swap.write('trial_ms', 120000)
    try:
        for (what, *_, says), file in zip(FAULTS, brains):
            brain = os.path.basename(file)[:-3]
            swap.load(file)
            if what == DISK:
                held = control.held()
                control.put_away(AWAY, total(held) // 2)
                check('memory of machines is on the disk', waited(lambda: control.held()['put_away'] > 0, 60), f'{control.held()["put_away"] // MIB} MiB')
            before, began = counts(), time.monotonic()
            swap.to(brain)
            swap.settled(wait=130)
            took = time.monotonic() - began
            if what == DISK and NO_ROOM in swap.read('wrong'):
                says = NO_ROOM
            check(f'a brain that {what} was found out', (swap.read('brain'), swap.read('last')) == (swap.BUILT_IN, 'wrong') and says in swap.read('wrong'),
                  f'after {took:.2f} s and {counts()["checked"] - before["checked"]} pages: {swap.read("wrong")}')
            if what == DISK:
                control.put_away(AWAY)
            good, more = goes_on(machine)
            check('and the machine goes on with its memory right', good, more)
            said = swap.unload(brain)
            check('the bad brain is out', not said, said)
    finally:
        swap.write('trial_ms', 0)
        hangs = copies.ended()
    check('every copy that started meanwhile had its memory right', not hangs and len(copies.said) > 2 and set(copies.said) == {'same'}, f'{copies.said} {hangs}')


def real_fix(machine, control):
    check('the machine is brought to the code of virtax 0.1.27', swap.to(OLD) == 'done' and swap.read('brain') == OLD)
    good, more = goes_on(machine)
    check('and goes on', good, more)
    before = counted(machine)
    try:
        control.put_away(AWAY, 0)
        taken = True
        time.sleep(20)
        during = counted(machine)
    except Failed as failed:
        taken, during = False, failed
    finally:
        control.put_away(AWAY)
    check('0.1.27 takes the order to keep nothing in memory, and the machine stands still', taken and during is None, f'{before} -> {during}')
    waited(lambda: counted(machine), 120)
    good, more = goes_on(machine)
    check('without the order it goes on', good, more)

    swap.write('trial_ms', 120000)
    ended = swap.to(FIXED)
    good, more = goes_on(machine)
    check('the machine is brought to 0.1.28, on trial, and goes on', ended == 'trial' and good, f'{ended} {more}')
    check('the new code is kept', swap.confirm() == 'done' and swap.read('brain') == FIXED)
    swap.write('trial_ms', 0)
    try:
        control.put_away(AWAY, 0)
        said = 'taken'
    except Failed as failed:
        said = str(failed)
    good, more = goes_on(machine)
    check('0.1.28 refuses the same order, and the machine goes on', said.endswith(f'failure {TOO_SMALL}') and good, f'{said}; {more}')


def ways(brain):
    """The calls into a brain: its faults, and the rest."""
    found = swap.calls()[brain]
    faults = found['fault'] + found['mkwrite']
    return faults, sum(found.values()) - faults


def one_first(machine, monitor, point, bad, bad_name, control):
    """New code gets one machine first. The same machine as before, while copies of it run on the old code."""
    copies = Copies(point)
    swap.write('trial_ms', 120000)
    swap.write('first', monitor)
    try:
        swap.load(bad)
        swap.to(bad_name)
        # It may have written all its memory already, and then this fault has nothing to forget. So it writes over a file that the point holds.
        subprocess.run(['vx', 'machine', 'exec', machine, '--', 'dd', 'if=/m/a', 'of=/m/cold', 'bs=1M', 'conv=notrunc'], check=True, capture_output=True, timeout=100)
        swap.settled(wait=130)
        good, more = goes_on(machine)
        check('bad code that gets one machine first is found out there, and the machine goes on',
              (swap.read('brain'), swap.read('last')) == (swap.BUILT_IN, 'wrong') and good, f'{swap.read("last")} {more}')
        said = swap.unload(bad_name)
        check('the bad brain is out', not said, said)
        before = ways(FIXED)
        ended, had = swap.to(FIXED), len(copies.said)
        good, more = goes_on(machine)
        waited(lambda: len(copies.said) > had + 1, 120)
        now = ways(FIXED)
        check('good code gets the faults of that machine and nothing else, while copies start on the old code',
              ended == 'first' and swap.read('state') == 'first' and good and now[0] > before[0] and now[1] == before[1] and len(copies.said) > had,
              f'{ended} {before} -> {now}, {len(copies.said) - had} copies, {more}')
        ended, before = swap.to_all(), counts()
        control.put_away(AWAY, total(control.held()) // 2)
        out = waited(lambda: control.held()['put_away'] > 0, 60)
        had = len(copies.said)
        waited(lambda: len(copies.said) > had + 1, 100)
        seen = {what: count - before[what] for what, count in counts().items()}
        check('good code on trial is not blamed while memory is short and goes to the disk', out and swap.read('state') == 'trial' and seen['checked'] > 1000
              and not seen['wrong'] and len(copies.said) > had, f'{control.held()["put_away"] // MIB} MiB there, {len(copies.said) - had} copies, {seen}')
        control.put_away(AWAY)
        good, more = goes_on(machine)
        check('then all machines go there', ended == 'trial' and swap.confirm() == 'done' and swap.read('brain') == FIXED and good, f'{ended} {more}')
    finally:
        swap.write('first', 0)
        swap.write('trial_ms', 0)
        hangs = copies.ended()
    check('every copy meanwhile had its memory right', not hangs and len(copies.said) > 2 and set(copies.said) == {'same'}, f'{copies.said} {hangs}')


def main():
    options = argparse.ArgumentParser()
    options.add_argument('folder')
    folder = os.path.abspath(options.parse_args().folder)
    control, machine, points, loaded = Control(), None, [], []
    lines = len(kernel_says())
    with tempfile.TemporaryDirectory() as to:
        try:
            print('== build', flush=True)
            brains = [build(f'{folder}/host', to, number, *how)[0] for number, (_, *how, _) in enumerate(FAULTS)]
            old = old_brain(folder, to)
            file = os.open(AWAY, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
            os.posix_fallocate(file, 0, 1024 * MIB)
            os.close(file)
            control.put_away(AWAY)
            machine = make('live-fix')
            subprocess.run(['vx', 'machine', 'exec', machine, '--', 'sh', '-c', 'cp /m/a /m/cold; cp /m/want /m/cold.want'], check=True)
            began, before = start_id(machine, 20), set(monitors())
            points.append(point := capture(machine, 'live-fix-start'))
            print('== bad updates', flush=True)
            bad_updates(machine, point, brains, control)
            print('== a real fix', flush=True)
            for name, file in ((OLD, old), (FIXED, f'{folder}/a/{FIXED}.ko')):
                swap.load(file)
                loaded.append(name)
            real_fix(machine, control)
            print('== one machine first', flush=True)
            swap.to(swap.BUILT_IN)
            points.append(capture(machine, 'live-fix-later'))
            number = next(number for number, fault in enumerate(FAULTS) if fault[0] == 'forgets to copy')
            one_first(machine, monitor_of(before), point, brains[number], os.path.basename(brains[number])[:-3], control)
            check('its files are right', files(machine) == 'same')
            check('it is the same machine in the same process', began is not None and start_id(machine, 20) == began and before and before <= set(monitors()))
        except BaseException:
            check('the test came to its end', False, traceback.format_exc())
        finally:
            with contextlib.suppress(OSError):
                control.put_away(AWAY)
            if swap.read('state') in ('trial', 'first'):
                swap.undo()
            if swap.read('brain') != swap.BUILT_IN:
                swap.to(swap.BUILT_IN)
            for name in loaded:
                said = swap.unload(name)
                check(f'{name} is out', not said, said)
            if machine:
                end(machine)
            for point in points:
                vx('point', 'remove', point)

            def let_go():
                with contextlib.suppress(OSError):
                    control.put_away()
                    return True
                return False
            check('the file for memory can go', waited(let_go, 60))
            with contextlib.suppress(FileNotFoundError):
                os.remove(AWAY)
    bad = trouble(kernel_says()[lines:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'fix: {len(failures)} checks failed' if failures else 'fix: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
