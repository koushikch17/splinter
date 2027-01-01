#!/usr/bin/env python3
"""Lets pages fail without a pause while virtax does what also moves pages: points, starts, removals, merges, putting away.

The pages fail through the module's own `fail`, which is what the hook calls, as a layer that has no spares yet must not
be damaged here. Every machine checks its own memory all the time, and every file is compared in the end.

usage: sudo python3 module/repair/test_moments.py points|merges|away [--rounds 24]     (after build.sh and load.sh)"""
import argparse
import fcntl
import os
import random
import struct
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from test_layers import NAMES, Machines, check, failures, file_right, held, settled, shared, trouble
from test_by_itself import AT_ONCE, one_round
from common import counted, inside, kernel_says, monitors, whole
from splinter_mix import Copy, capture, start_id, vx, waited
from test_catch import content, frame_at, frames
from test_repair import number, told

AWAY = '/var/tmp/repair-away'
NO_LIMIT = (1 << 64) - 1
HELD = 40          # bytes of the answer to what is in memory and what is put away
NOT_OURS = 2      # ENOENT: in no layer that has spares, for the moment


def control(which, data):
    """An order to virtax's module."""
    data = bytearray(data)
    with open('/dev/virtax-control', 'rb+', buffering=0) as device:
        fcntl.ioctl(device, 3 << 30 | len(data) << 16 | ord('x') << 8 | which, data)
    return data


def put_away(path, keep):
    answer = control(11, struct.pack('<4096sQQQII', path.encode(), keep, 0, 0, 0, 0))
    return struct.unpack_from('<I', answer, 4096 + 24)[0] == 0


def in_memory_and_away():
    return struct.unpack_from('<QQ', control(12, bytes(HELD)))


def fail_here(frame):
    try:
        told('fail', frame)
    except OSError as error:
        return error.errno
    return 0


class Failing:
    """One page after the other fails while the block runs. `pages` gives the places to choose from: (process, address)."""
    def __init__(self, pages):
        self.pages, self.answers, self.stop = pages, Counter(), threading.Event()
        self.thread = threading.Thread(target=self.run)

    def run(self):
        while not self.stop.is_set():
            places = self.pages()
            if not places:
                time.sleep(0.05)
                continue
            process, address = random.choice(places[-8:] if random.random() < 0.3 else places)      # some fail again and again
            try:
                content(process, address)      # maps it, if the last repair unmapped it
                frame = frame_at(process, address)
            except OSError as error:
                self.answers[f'not readable: {error.errno}'] += 1
                continue
            if frame:
                self.answers[fail_here(frame)] += 1

    def __enter__(self):
        self.before = {name: number(name) for name in ('mended', 'pages_lost', 'shared', 'merges', 'handed_over', 'again')}
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        self.more = {name: number(name) - was for name, was in self.before.items()}

    def told(self, when):
        others = {answer: count for answer, count in self.answers.items() if answer not in (0, NOT_OURS)}
        check(f'{when}: every failed page was rebuilt', not others and self.more['pages_lost'] == 0 and self.answers[0] > 100, f'{self.answers[0]} rebuilt, other answers {others}')
        print(f'     {self.answers[NOT_OURS]} pages were in a layer without spares for the moment')


def nothing_wrong(machines, files, when):
    counts = {each: counted(each) for each in machines}
    good = all(waited(lambda: (counted(each) or (0,))[0] >= (count or (0,))[0] + 2, 90) and counted(each)[1] == 0 for each, count in counts.items())
    check(f'{when}: every machine has its memory right', good and all(whole(each) for each in machines), counts)
    check(f'{when}: and every file', all(file_right(each, name) for each in machines for name in files(each)))


def many_points(machines, places, rounds):
    """Points, starts from them, and removals."""
    with Failing(lambda: places) as failing, ThreadPoolExecutor(AT_ONCE) as pool:
        good = list(pool.map(lambda which: one_round(machines.points[0], which), range(rounds)))
    check(f'{rounds} rounds of a point, two starts and the removal', all(good), good.count(True))
    failing.told('points, starts and removals')


def write_part(machine, which):
    return inside(machine, f'dd if=/dev/urandom of=/m/part{which} bs=1M count=2 2>/dev/null; md5sum </m/part{which} >/m/part{which}.want; echo made') == 'made'


def merges(machines, times):
    """Points of one machine are taken and removed until virtax merges the layers they leave. Pages of those layers fail."""
    told('merge_linger_ms', 300)
    places, parts = [], []
    with Copy(machines.points[0], 'merging') as copy:
        process = newest_monitor(set(machines.process.values()))
        with Failing(lambda: places) as failing:
            for which in range(times):
                before = set(resident(process))
                written = write_part(copy.id, which)
                check('a part is written', written) if not written else None
                parts.append(f'part{which}')
                # What is written now lies in the layer that the point makes of it. Nobody writes there again.
                fresh = [place for place in resident(process) if place not in before][:512]
                vx('point', 'remove', capture(copy.id, f'merging-{which}'))
                places = places + fresh
                time.sleep(0.5)
                if process not in monitors():
                    break
            time.sleep(3)
        failing.told('merges')
        check('the machine runs on', process in monitors(), f'after {len(parts)} points')
        print(f'     {failing.more["merges"]} merges; {failing.more["handed_over"]} lost pages were in a merged layer that nobody saw yet, and {failing.more["shared"]} in several layers, {failing.more["again"]} failed again in one merge')
        check('virtax merged layers meanwhile', failing.more['merges'] >= 2, failing.more['merges'])
        check('and some failed just when a merge had gathered them', failing.more['handed_over'] > 0, failing.more['handed_over'])
        check('and some failed again in the same merge', failing.more['again'] > 0, failing.more['again'])
        told('merge_linger_ms', 0)
        nothing_wrong([copy.id], lambda _: [*NAMES[:1], *parts], 'after the merges')
        later = capture(copy.id, 'merged')
        with Copy(later, 'merged-copy') as again:
            nothing_wrong([again.id], lambda _: [*NAMES[:1], *parts], 'a copy of the merged machine')
        vx('point', 'remove', later)


def resident(process):
    return [(process, address) for _, address in frames(process, monitors().get(process, [])).values()]


def newest_monitor(known):
    return max((process for process, places in monitors().items() if process not in known and len(frames(process, places)) > 2000), default=0)


def putting_away(machines, places, rounds):
    """Most of the machines' memory goes to a file and comes back as they use it, while pages fail."""
    with open(AWAY, 'wb') as file:
        os.posix_fallocate(file.fileno(), 0, 2 << 30)
    held_before = in_memory_and_away()[0]
    check('virtax takes the order to put memory away', put_away(AWAY, int(held_before * 0.7)))
    most, stop = [0], threading.Event()

    def watch():
        while not stop.wait(0.2):
            most[0] = max(most[0], in_memory_and_away()[1])
    watching = threading.Thread(target=watch)
    watching.start()
    try:
        with Failing(lambda: places) as failing:
            good = [one_round(machines.points[0], f'away-{which}') for which in range(rounds)]
            time.sleep(10)
        check(f'{rounds} rounds while memory is put away', all(good), good.count(True))
        failing.told('putting away')
    finally:
        stop.set()
        watching.join()
        put_away(AWAY, NO_LIMIT)
    print(f'     {held_before >> 20} MiB were in memory before, and up to {most[0] >> 20} MiB were put away')
    check('much was put away', most[0] > 50 << 20, most[0] >> 20)


def main():
    options = argparse.ArgumentParser()
    options.add_argument('part', choices=('points', 'merges', 'away'))
    options.add_argument('--rounds', type=int, default=24)
    options = options.parse_args()
    machines, said = Machines(), len(kernel_says())
    settled()
    first = held()
    try:
        machines.build()
        began = {each: start_id(each) for each in machines.has}
        check('every layer has its spares', settled())
        places = [place for name in NAMES for page in shared(machines, name) for place in page.places.items()]
        told('spoil', 1)
        if options.part == 'points':
            many_points(machines, places, options.rounds)
        elif options.part == 'merges':
            merges(machines, options.rounds)
        else:
            putting_away(machines, places, options.rounds)
        nothing_wrong(machines.has, lambda each: machines.has[each], 'in the end')
        check('no machine was started again', {each: start_id(each) for each in machines.has} == began)
    finally:
        told('spoil', 0)
        told('merge_linger_ms', 0)
        machines.end()
        if os.path.exists(AWAY):
            check('the file is let go of', waited(let_go, 30))
            os.remove(AWAY)
    check('nothing is left of the spares', waited(lambda: held() == first, 30), f'{first} before and {held()} now')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def let_go():
    try:
        return put_away('', NO_LIMIT)
    except OSError:
        return False


if __name__ == '__main__':
    sys.exit(main())
