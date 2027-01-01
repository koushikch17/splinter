#!/usr/bin/env python3
"""Why the first machine looks at its memory less often than its copies: a point is taken of it again and again, and of them never.

usage: proof/run.sh proof/first_machine.py FOLDER     (after the attach module and brains.py)

On virtax's own code and then on ours: the machine alone, with copies that start and end, and with points that are taken and removed.
It writes down when each look ended, so that the look with the point in it can be told from the one after."""
import os
import statistics
import sys
import time

import attached
import swap
from common import PROGRAM, check, failures, inside, monitors
from crowd import IMAGE, copy_of
from splinter_mix import capture, disk_from, end, vx, waited
from test_catch import frames

TIMED = PROGRAM.replace('\ndone', '\n  read up rest </proc/uptime; echo $up >>/m/times\ndone')
SECONDS = 20


def faults(process):
    """Memory faults of all threads of a monitor."""
    return sum(int(open(f'/proc/{process}/task/{task}/stat').read().rsplit(')', 1)[1].split()[7]) for task in os.listdir(f'/proc/{process}/task'))


def looks(machine):
    said = inside(machine, 'cat /m/times')
    if said is None and not waited(lambda: inside(machine, 'test -s /m/times && echo yes'), 30):
        return []
    at = [float(line) for line in (said or inside(machine, 'cat /m/times') or '').split()]
    return [after - before for before, after in zip(at, at[1:])]


def phase(what, machine, process, each):
    """Does `each` again and again for a while, and says how the looks went meanwhile."""
    before, fault, began, times, took = len(looks(machine)), faults(process), time.monotonic(), 0, []
    while time.monotonic() - began < SECONDS:
        start = time.monotonic()
        each(times)
        took.append(time.monotonic() - start)
        times += 1
    seconds, fault, new = time.monotonic() - began, faults(process) - fault, looks(machine)[before:]
    print(f'     {what:36} {len(new) / seconds:6.1f} looks a second, one takes {statistics.median(new or [0]):.2f} s and {max(new or [0]):.2f} at most; '
          f'{times} times, {statistics.median(took):.2f} s each; {fault} faults, {fault / max(1, times):.0f} each time', flush=True)
    return len(new) / seconds


def main():
    folder, known = os.path.abspath(sys.argv[1]), set(monitors())
    machine = vx('machine', 'create', disk_from(IMAGE, 'first'), '--name', 'first', '--cpus', '1', '--memory', '256M', '--user', '0',
                 '--wait', '--', 'sh', '-c', TIMED, wait=60)['id']
    check('it looks', waited(lambda: len(looks(machine)) > 5, 40))
    process = max((each for each in monitors() if each not in known), key=lambda each: len(frames(each, monitors()[each])))
    point = capture(machine, 'first')

    def copies(number):
        end(copy_of(point, f'{code}-{number}'))

    def points(number):
        vx('point', 'remove', capture(machine, f'{code}-{number}'))

    def seldom(number):
        points(f'seldom-{number}')
        time.sleep(4)
    for code in ('stock', 'ours'):
        if code == 'ours':
            attached.on(folder)
            before = swap.calls()[attached.BUILT_IN]
        alone = phase(f'{code}: alone', machine, process, lambda _: time.sleep(1))
        phase(f'{code}: copies start and end', machine, process, copies)
        often = phase(f'{code}: points without a break', machine, process, points)
        phase(f'{code}: a point each 4 s', machine, process, seldom)
        check(f'{code}: points slow it down', often < alone / 2, f'{alone:.1f} {often:.1f}')
    after = swap.calls()[attached.BUILT_IN]
    print('     our code was called:', {way: count - before[way] for way, count in after.items() if count != before[way]})
    attached.off()
    print(f'first_machine: {len(failures)} failed: {failures}' if failures else 'first_machine: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
