#!/usr/bin/env python3
"""Lets pages of memory fail that several running machines share, and sees whether they are rebuilt under them.

The failure is simulated: Linux is told that the page failed (hard_offline_page), as it is told when a memory chip
reports one. No chip fails, and no processor raises an alarm.

To make it honest the module overwrites the whole failed page with a pattern before it rebuilds it (`spoil`). Without
that, a repair that wrongly used the old page would still look right. It does so when the page is unmapped and every
machine that wants it waits, because a real chip raises an alarm for who reads the page earlier, and here they would
read the pattern and nobody would tell them.

usage: sudo python3 module/first/test_repair.py FOLDER [--times 300]     (after build.sh and load.sh)"""
import argparse
import random
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter

from common import check, counted, failures, kernel_says, make, monitors, trouble, whole
from splinter_mix import Copy, capture, end, start_id, vx, waited
from test_catch import PAGE, content, fail, frame_at, frames, poisoned

COPIES = 4
PATTERN = b'\xdb' * 64


def told(name, value=None):
    with open(f'/sys/module/virtax_host/parameters/{name}', 'r' if value is None else 'w') as file:
        return file.read().strip() if value is None else file.write(str(value))


def number(name):
    return int(told(name))


def file_pages(machine):
    """The pages of the 16 MiB that each machine compares all the time and never writes."""
    data = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'cat', '/m/a'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60).stdout
    check('the 16 MiB can be read', len(data) == 16 << 20, len(data))
    return {data[at:at + PAGE] for at in range(0, len(data), PAGE)}


def group(index):
    return index // 64, index % 4


def spread(pages, count):
    return pages[::max(1, len(pages) // count)][:count]


class Shared:
    """A page that all machines have at one place: {process: address}."""
    def __init__(self, at, frame, places):
        self.at, self.frame, self.places = at, frame, places

    def frames(self):
        return {process: frame_at(process, address) for process, address in self.places.items()}

    def contents(self):
        return {process: content(process, address) for process, address in self.places.items()}


def shared_pages(mine):
    maps = {process: frames(process, places) for process, places in mine.items()}
    check('every monitor has its machine\'s memory mapped', len(maps) == COPIES + 1, {process: len(found) for process, found in maps.items()})
    first = next(iter(maps.values()))
    often = Counter(frame for frame, _ in first.values())
    return [Shared(at, frame, {process: found[at][1] for process, found in maps.items()}) for at, (frame, _) in sorted(first.items())
            if often[frame] == 1 and all(at in found and found[at][0] == frame for found in maps.values())]


def main():
    options = argparse.ArgumentParser()
    options.add_argument('folder')
    options.add_argument('--times', type=int, default=300)
    options = options.parse_args()
    before = set(monitors())
    machine, points, copies, loaded = make('mem-test'), [], [], False
    try:
        points.append(capture(machine, 'mem-point'))
        for which in range(COPIES):
            copies.append(Copy(points[0], f'mem-{which}'))
        check(f'{COPIES} copies of one point run', all(copy.running for copy in copies), [copy.why for copy in copies if copy.why])
        machines = [machine, *(copy.id for copy in copies)]
        check('all have their memory right', all(whole(each) for each in machines))
        # virtax keeps a monitor ready with a small start of a machine in it. It has less mapped than the 16 MiB ours check.
        mine = {process: places for process, places in monitors().items() if process not in before and len(frames(process, places)) > 4096}
        loaded = subprocess.run(['insmod', f'{options.folder}/catch/virtax_catch.ko']).returncode == 0
        check('the hook is in place', loaded)
        if not failures:
            run(options.times, points[0], machines, mine)
    finally:
        if loaded:
            subprocess.run(['rmmod', 'virtax_catch'], check=True)
        told('protect', 0)
        for copy in copies:
            copy.end()
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def run(times, point, machines, mine):
    said = len(kernel_says())
    known = file_pages(machines[0])
    shared = [(page, was) for page in shared_pages(mine) if any(was := content(*next(iter(page.places.items()))))]
    safe = [page for page, was in shared if was in known]
    other = [page for page, was in shared if was not in known]
    print(f'     {len(shared)} pages with data are shared by all {len(mine)} machines, {len(safe)} of them of the 16 MiB')
    check('there are enough of both kinds', len(safe) > times and len(other) > times // 2)
    if failures:
        return
    began, rounds = [start_id(each) for each in machines], [counted(each) for each in machines]

    told('protect', safe[0].frame)
    data, spare = number('data_pages'), number('spare_pages')
    print(f'     the spare: {spare} pages ({spare * PAGE >> 20} MiB) for {data} pages ({data * PAGE >> 20} MiB), {spare / data:.1%} more, '
          f'made in {number("spare_ns") / 1e6:.0f} ms')
    told('spoil', 1)

    # The machines run on: one that writes to a shared page gets a page of its own there, and shares it no more.
    picked = spread(safe[1:], times - times // 2) + spread(other, times // 2)
    answers, skipped, wrong, marked, alone, same, written = Counter(), 0, 0, 0, 0, 0, 0
    find, repair, whole_call = [], [], []
    for page in picked:
        now = page.frames()
        if set(now.values()) != {page.frame}:
            skipped += 1      # somebody wrote there since we looked
            continue
        was = content(*next(iter(page.places.items())))
        started = time.perf_counter()
        answers[fail(page.frame)] += 1
        whole_call.append((time.perf_counter() - started) * 1e6)
        find.append(number('find_ns') / 1000)
        repair.append(number('mend_ns') / 1000)
        marked += poisoned(page.frame)
        new, after, now = number('last_frame'), page.contents(), page.frames()
        on_new = [process for process in now if now[process] == new and new != page.frame]
        wrong += sum(after[process] != was for process in on_new) + sum(PATTERN in found for found in after.values())
        wrong += page.frame in now.values()
        own = len(now) - len(on_new)
        written += own
        same += own == 0
        alone += len(on_new) == 0
    done = len(picked) - skipped
    check(f'{times} pages or nearly all of them failed, one after the other', done >= 100 and done >= times * 0.9, f'{done} failed, {skipped} no longer shared')
    check('Linux got the answer 0 each time', answers == {0: done}, dict(answers))
    check('each was rebuilt', number('mended') == done and number('refused') == 0, f'{number("mended")} rebuilt, {number("refused")} refused')
    check('each failed page is marked as failed', marked == done)
    check('the machines have the same new page there, byte for byte what it was', wrong == 0 and alone == 0 and same >= done * 0.8,
          f'{same} in all {len(mine)} machines, {written} times a machine had written there, {wrong} wrong')
    print(f'     a repair took {statistics.median(repair):.0f} us at the median, {max(repair):.0f} us at most; before that the page was looked for '
          f'{statistics.median(find):.0f} us; the whole call took {statistics.median(whole_call):.0f} us')
    print(f'     pages somebody still held when they were unmapped: {number("elsewhere")}')

    while_starting(point, safe[:len(safe) // 2])

    counts = [counted(each) for each in machines]
    check('every machine checks its memory three more times', all(waited(lambda: (counted(each) or (0,))[0] >= count[0] + 3, 60)
                                                                  for each, count in zip(machines, counts)))
    counts = [counted(each) for each in machines]
    check('no check of any machine was wrong', all(count[1] == 0 and count[0] > first[0] for count, first in zip(counts, rounds)), counts)
    check('all have their 16 MiB right', all(whole(each) for each in machines))
    check('no machine was started again', [start_id(each) for each in machines] == began and None not in began)
    check('their monitors are the same processes', set(mine) <= set(monitors()))
    with Copy(point, 'mem-late') as late:
        check('a copy made afterwards runs and has its memory right', late.running and whole(late.id), late.why)
        first = counted(late.id) or (0, 0)
        check('and it stays right', waited(lambda: (counted(late.id) or (0,))[0] >= first[0] + 3, 30) and counted(late.id)[1] == 0, counted(late.id))

    left = [page for page in safe if set(page.frames().values()) == {page.frame}]
    broken_rule(left[-1], machines)
    two_lost([page for page in left if group(page.at // PAGE) != group(left[-1].at // PAGE)])
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])


def while_starting(point, pages):
    """Pages fail without a pause while three new copies start, which fault on all they touch. So faults and repairs meet."""
    good, done, answers, before = [], threading.Event(), Counter(), number('mended')

    def start():
        try:
            for which in range(3):
                with Copy(point, f'mem-during-{which}') as copy:
                    good.append(copy.running and whole(copy.id))
        finally:
            done.set()

    starting = threading.Thread(target=start)
    starting.start()
    while not done.is_set():
        process, address = next(iter(random.choice(pages).places.items()))
        content(process, address)      # maps it, if the last repair unmapped it
        answers[fail(frame_at(process, address))] += 1
    starting.join()
    check('pages are rebuilt while new copies start', set(answers) == {0} and number('mended') - before == answers[0], dict(answers))
    check('and the new copies have their memory right', good == [True] * 3, good)


def two_lost(left):
    """Two pages of one group fail before either is rebuilt. The first is marked as failed and not repaired."""
    one, two = next((one, two) for one in left for two in left if one.at < two.at and group(one.at // PAGE) == group(two.at // PAGE))
    mended, refused, said = number('mended'), number('refused'), len(kernel_says())
    told('mend', 0)
    first = fail(one.frame), number('last_index')
    told('mend', 1)
    second = fail(two.frame), number('last_index')
    check('the two are in one group', group(first[1]) == group(second[1]) and first[1] != second[1], f'{first[1]} and {second[1]}')
    check('of two lost pages of one group the second is not rebuilt, and it says so', second[0] != 0 and number('refused') == refused + 1
          and number('mended') == mended, f'error {second[0]}')
    print('\n'.join(f'     {line}' for line in kernel_says()[said:] if 'cannot be rebuilt' in line))
    contents = [*one.contents().values(), *two.contents().values()]      # this maps them again, after the repair unmapped them
    frames_now = one.frames(), two.frames()
    check('and nothing was put in their place', [set(now.values()) for now in frames_now] == [{one.frame}, {two.frame}] and number('last_frame') == 0,
          f'{frames_now}, were {one.frame} and {two.frame}')
    check('so what is there is the failed page, here its pattern', all(found == PATTERN * (PAGE // len(PATTERN)) for found in contents))


def broken_rule(page, machines):
    """The same failure with the repair switched off: this test and the machines must notice."""
    told('mend', 0)
    was = content(*next(iter(page.places.items())))
    check('without the repair the failure is answered too', fail(page.frame) == 0)
    now = page.contents()
    check('and this test sees wrong memory in every machine', all(found != was and PATTERN in found for found in now.values()))
    check('and every machine notices by itself', all(waited(lambda: (counted(each) or (0, 0))[1] > 0, 60) for each in machines),
          [counted(each) for each in machines])
    told('mend', 1)


if __name__ == '__main__':
    sys.exit(main())
