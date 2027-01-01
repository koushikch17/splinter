#!/usr/bin/env python3
"""Takes over the virtax_host that runs, under real machines, and gives it back, many times.

Five machines run all the time and compare 16 MiB of their memory. Meanwhile copies start and end and points are taken.
In each round shared pages fail (simulated: Linux is told so, and the page is overwritten before it is rebuilt).

usage: proof/run.sh attach/test_attach.py FOLDER take|attach [--rounds 20] [--pages 50]     (after build.sh)"""
import argparse
import os
import subprocess
import sys
import threading
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'module', 'first'))
from common import check, counted, failures, inside, kernel_says, make, monitors, trouble, whole
from splinter_mix import Failed, capture, end, start_id, vx, waited
from test_catch import fail, frames

COPIES = 4


def copy_of(point, name):
    boot = next(disk['disk'] for disk in vx('point', 'get', point)['disks'] if disk['name'] == 'boot')
    disk = vx('disk', 'copy', boot, '--name', name)['id']
    vx('disk', 'wait', disk)
    machine = vx('machine', 'create', disk, '--point', point, '--name', name)['id']
    vx('machine', 'wait', machine, 'running', wait=30)
    return machine


class Module:
    def __init__(self, folder, kind):
        self.kind, self.name = kind, f'virtax_{kind}'
        self.file = f'{folder}/{"attach" if kind == "attach" else self.name}/{self.name}.ko'
        self.bad = f'{folder}/bad/virtax_brain_bad.ko'
        self.patch = f'/sys/kernel/livepatch/{self.name}'

    def read(self, name):
        with open(f'/sys/module/{self.name}/parameters/{name}') as file:
            return file.read().strip()

    def write(self, name, value):
        with open(f'/sys/module/{self.name}/parameters/{name}', 'w') as file:
            file.write(str(value))

    def over(self, wait=120):
        """Waits until every task has changed over; says how many seconds that took."""
        began, late = time.monotonic(), ''
        while True:
            try:
                with open(f'{self.patch}/transition') as file:
                    if file.read().strip() == '0':
                        return time.monotonic() - began, late
            except OSError:
                return time.monotonic() - began, late
            if time.monotonic() - began > wait:
                return None, late
            if time.monotonic() - began > 5 and not late:
                late = self.waiting()
            time.sleep(0.02)

    def waiting(self):
        """Which tasks have not changed over."""
        try:
            with open(f'{self.patch}/enabled') as file:
                wanted = file.read().strip()
        except OSError:
            return ''
        found = Counter()
        for process in filter(str.isdigit, os.listdir('/proc')):
            try:
                for task in os.listdir(f'/proc/{process}/task'):
                    with open(f'/proc/{process}/task/{task}/patch_state') as file:
                        if file.read().strip() not in (wanted, '-1'):
                            with open(f'/proc/{process}/task/{task}/comm') as name:
                                found[name.read().strip()] += 1
            except OSError:
                pass
        return dict(found)

    def to(self, brain, wait=30):
        self.write('brain', brain)
        waited(lambda: self.read('state') in ('idle', 'trial'), wait)
        return self.read('state'), self.read('last')


class Busy(threading.Thread):
    """Copies start and end and points are taken, all the time."""
    def __init__(self, machine, point):
        super().__init__(daemon=True)
        self.machine, self.point, self.stop, self.copies, self.points, self.bad = machine, point, False, 0, 0, []

    def run(self):
        number = 0
        while not self.stop:
            number += 1
            try:
                copy = copy_of(self.point, f'busy-{number}')
                good = waited(lambda: whole(copy), 15)
                if not good:
                    self.bad.append(f'copy {number}: {inside(copy, "cat /m/count; md5sum </m/a; cat /m/want")}')
                end(copy)
                self.copies += 1
                point = capture(self.machine, f'busy-{number}')
                vx('point', 'remove', point)
                self.points += 1
            except (Failed, OSError, StopIteration) as failed:
                self.bad.append(f'{number}: {failed}')
                time.sleep(1)


def main():
    options = argparse.ArgumentParser()
    options.add_argument('folder')
    options.add_argument('kind', choices=('take', 'attach'))
    options.add_argument('--rounds', type=int, default=20)
    options.add_argument('--pages', type=int, default=50)
    options = options.parse_args()
    module, said, known = Module(options.folder, options.kind), len(kernel_says()), set(monitors())
    first = make('attach')
    point = capture(first, 'attach')
    machines = [first] + [copy_of(point, f'attach-{which}') for which in range(COPIES)]
    check('five machines run with their memory right', all(waited(lambda: whole(each), 20) for each in machines))
    mine = {process for process, places in monitors().items() if process not in known and len(frames(process, places)) > 4096}
    check('their five monitors are found', len(mine) == COPIES + 1, sorted(mine))
    starts = [start_id(each) for each in machines]
    with open('/sys/module/virtax_host/srcversion') as file:
        print('     virtax_host, source', file.read().strip(), flush=True)
    busy = Busy(first, point)
    busy.start()
    ons, offs, asked, rebuilt = [], [], 0, 0
    for number in range(1, options.rounds + 1):
        if failures:
            break
        done = one_round(module, number, options.pages, machines, mine)
        ons.append(done[0]); offs.append(done[1]); asked += done[2]; rebuilt += done[3]
    busy.stop = True
    busy.join(90)
    before = {each: counted(each) or (0, 0) for each in machines}
    on = [bool(waited(lambda: (counted(each) or (0,))[0] >= before[each][0] + 3, 60)) for each in machines]
    counts = [counted(each) for each in machines]
    check('all five machines go on', all(on), on)
    check('they never found a wrong byte', all(count and count[1] == 0 for count in counts), f'(rounds, wrong): {counts}')
    check('their memory is right', all(whole(each) for each in machines))
    check('the same five processes', mine <= set(monitors()), sorted(mine))
    check('no Linux started again', [start_id(each) for each in machines] == starts)
    check('the copies that started meanwhile were right', not busy.bad and busy.copies > 0, f'{busy.copies} copies, {busy.points} points, {busy.bad[:4]}')
    print(f'     {len(ons)} rounds. Taking over took {[round(each or -1, 1) for each in ons]} s, giving back {[round(each or -1, 1) for each in offs]} s')
    print(f'     {asked} shared pages failed, {rebuilt} rebuilt')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    if not failures:
        for each in machines:
            end(each)
        vx('point', 'remove', point)
        left = subprocess.run(['rmmod', 'virtax_host'], capture_output=True, text=True).stderr.strip()
        print('     rmmod virtax_host at the end says:', left or 'unloaded')
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def one_round(module, number, pages, machines, mine):
    began = time.monotonic()
    ran = subprocess.run(['insmod', module.file], capture_output=True, text=True)
    check(f'round {number}: loaded', ran.returncode == 0, ran.stderr.strip())
    if ran.returncode:
        return None, None, 0, 0
    on, late = module.over()
    on = on is not None and time.monotonic() - began
    check(f'round {number}: every task has changed over', bool(on), f'{on or 0:.1f} s; late after 5 s: {late}')
    if not on:
        return None, None, 0, 0
    if module.kind == 'attach':
        module.write('check_always', 1)
        answer = module.to('built-in')
        check(f'round {number}: our code answers', module.read('brain') == 'built-in', answer)
    module.write('arm', 1)
    shared, asked, rebuilt = [], 0, 0
    waited(lambda: int(module.read('data_pages')) > 4096, 20)
    time.sleep(2)
    module.write('spoil', 1)
    now = {process: frames(process, places) for process, places in monitors().items() if process in mine}
    one = now[min(now)]
    shared = [frame for at, (frame, _) in sorted(one.items()) if all(at in each and each[at][0] == frame for each in now.values())]
    mended = int(module.read('mended'))
    answers = Counter(fail(frame) for frame in shared[number % 7::max(1, len(shared) // pages)][:pages])
    asked, rebuilt = sum(answers.values()), int(module.read('mended')) - mended
    check(f'round {number}: failed pages are rebuilt', asked > 0 and set(answers) == {0} and rebuilt == asked,
          f'{rebuilt} of {asked}; {len(shared)} pages are shared; answers {dict(answers)}')
    if module.kind == 'attach':
        said = subprocess.run(['insmod', module.bad], capture_output=True, text=True)
        module.write('trial_ms', 30000)
        module.write('brain', 'virtax_brain_bad')
        waited(lambda: module.read('state') == 'idle', 40)
        check(f'round {number}: wrong code is caught', module.read('last') == 'wrong' and module.read('brain') == 'built-in',
              f'{module.read("last")}: {module.read("wrong")}; refused {module.read("pages_wrong")} of {module.read("pages_checked")}, unsure {module.read("pages_unsure")} {said.stderr.strip()}')
        module.write('trial_ms', 0)
        subprocess.run(['rmmod', 'virtax_brain_bad'])
    module.write('spoil', 0)
    module.write('arm', 0)
    if module.kind == 'attach':
        check(f'round {number}: back to virtax\'s own code', module.to('stock') and module.read('brain') == 'stock', module.read('last'))
    began = time.monotonic()
    with open(f'{module.patch}/enabled', 'w') as file:
        file.write('0')
    off, late = module.over()
    ran = subprocess.run(['rmmod', module.name], capture_output=True, text=True)
    off = off is not None and ran.returncode == 0 and time.monotonic() - began
    check(f'round {number}: given back', bool(off), f'{off or 0:.1f} s; late after 5 s: {late} {ran.stderr.strip()}')
    right = [count and count[1] == 0 for count in map(counted, machines)]
    check(f'round {number}: the machines are right', all(right), right)
    return on or None, off or None, asked, rebuilt


if __name__ == '__main__':
    sys.exit(main())
