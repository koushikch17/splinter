#!/usr/bin/env python3
"""Lets pages fail in three layers that running machines share, and sees whether each is rebuilt under all of them.

One machine writes a file and a point is taken. A copy of it writes a second file, and a point is taken of the copy. A
copy of that writes a third. So each file's pages lie in a layer of their own, and seven machines share them unequally.

The failures are simulated, as module/first/test_repair.py says, and a failed page is overwritten before it is rebuilt.

Nothing is switched on: the module makes the spares by itself.

usage: sudo python3 module/repair/test_layers.py [--times 100]     (after build.sh and load.sh)"""
import argparse
import os
import random
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'first'))
from common import check, counted, failures, inside, kernel_says, make, monitors, trouble, whole
from splinter_mix import Copy, capture, end, start_id, vx, waited
from test_catch import PAGE, fail, frames, poisoned
from test_repair import PATTERN, Shared, number, spread, told

NAMES = ('first', 'second', 'third')
SIZE = 8      # MiB in each file


def write_file(machine, name):
    made = inside(machine, f'dd if=/dev/urandom of=/m/{name} bs=1M count={SIZE} 2>/dev/null; md5sum </m/{name} >/m/{name}.want; echo made')
    check(f'the {name} file is written', made == 'made', made)


def file_right(machine, name):
    """This also maps the file's pages in the machine."""
    return inside(machine, f'md5sum </m/{name} | cmp - /m/{name}.want && echo same') == 'same'


def pages_of(machine, name):
    data = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'cat', f'/m/{name}'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60).stdout
    check(f'the {name} file can be read', len(data) == SIZE << 20, len(data))
    return {data[at:at + PAGE] for at in range(0, len(data), PAGE)}


def settled():
    """Waits until the module has looked at all layers there are now, and every one has its spares."""
    looks = number('looks')
    return waited(lambda: number('looks') > looks + 1 and number('waiting') == 0, 30)


def held():
    return {name: number(name) for name in ('layers', 'data_pages', 'spare_pages', 'alive')}


class Machines:
    """Seven machines, and which of the files each has. Also the process that runs each."""
    def __init__(self):
        self.has, self.process, self.copies, self.points, self.first = {}, {}, [], [], None

    def added(self, start, files):
        before = set(monitors())
        machine = start()
        # virtax keeps a monitor ready with a small start of a machine in it: the new one is the one with much mapped.
        new = [process for process, places in monitors().items() if process not in before and len(frames(process, places)) > 2000]
        check('one more monitor runs', len(new) == 1, new)
        self.has[machine], self.process[machine] = files, new[0] if new else 0
        return machine

    def copy(self, point, name, files):
        def start():
            copy = Copy(self.points[point], name)
            self.copies.append(copy)
            check(f'{name} runs', copy.running, copy.why)
            check(f'{name} has its memory right', whole(copy.id) and all(file_right(copy.id, file) for file in files))
            return copy.id
        return self.added(start, files)

    def build(self):
        self.first = self.added(lambda: make('layers'), NAMES[:1])
        write_file(self.first, NAMES[0])
        self.points.append(capture(self.first, 'layers-1'))
        one = self.copy(0, 'layers-1a', NAMES[:1])
        self.copy(0, 'layers-1b', NAMES[:1])
        write_file(one, NAMES[1])
        self.has[one] = NAMES[:2]
        self.points.append(capture(one, 'layers-2'))
        two = self.copy(1, 'layers-2a', NAMES[:2])
        self.copy(1, 'layers-2b', NAMES[:2])
        write_file(two, NAMES[2])
        self.has[two] = NAMES
        self.points.append(capture(two, 'layers-3'))
        self.copy(2, 'layers-3a', NAMES)
        self.copy(2, 'layers-3b', NAMES)

    def with_file(self, name):
        return [machine for machine, files in self.has.items() if name in files]

    def end(self):
        for copy in self.copies:
            copy.end()
        if self.first:
            end(self.first)
        for point in reversed(self.points):
            vx('point', 'remove', point)


def shared(machines, name):
    """The file's pages that every machine which has the file maps from one and the same page frame."""
    mine = machines.with_file(name)
    check(f'the {name} file is right in {len(mine)} machines', all(file_right(each, name) for each in mine))
    places = monitors()
    maps = {machines.process[each]: frames(machines.process[each], places[machines.process[each]]) for each in mine}
    others = [frames(process, places[process]) for machine, process in machines.process.items() if machine not in mine]
    known, found = pages_of(mine[0], name), []
    smallest = min(maps.values(), key=len)
    for at, (frame, _) in sorted(smallest.items()):
        if all(at in each and each[at][0] == frame for each in maps.values()) and not any(each.get(at, (0,))[0] == frame for each in others):
            page = Shared(at, frame, {process: each[at][1] for process, each in maps.items()})
            if next(iter(page.contents().values())) in known:
                found.append(page)
    return found


class Tally:
    """What happened to the failed pages of one file."""
    def __init__(self):
        self.failed = self.skipped = self.wrong = self.right = self.own = self.marked = 0
        self.answers, self.layers = set(), set()


def fail_page(page, tally, times):
    if set(page.frames().values()) != {page.frame}:
        tally.skipped += 1      # somebody wrote there since we looked
        return
    was = next(iter(page.contents().values()))
    tally.answers.add(fail(page.frame))
    times.append({name: number(f'{name}_ns') / 1000 for name in ('find', 'mend', 'wait', 'zap')})
    tally.layers.add(number('last_layer'))
    new, after, now = number('last_frame'), page.contents(), page.frames()
    tally.failed += 1
    tally.marked += poisoned(page.frame)
    for process in now:
        if PATTERN in after[process] or now[process] == page.frame:
            tally.wrong += 1
        elif now[process] != new:
            tally.own += 1      # the machine has written there meanwhile
        elif after[process] == was:
            tally.right += 1
        else:
            tally.wrong += 1


def fail_many(machines, times):
    picked, tallies, spent = [], {name: Tally() for name in NAMES}, []
    for name in NAMES:
        found = shared(machines, name)
        print(f'     the {name} file: {len(found)} pages shared by exactly its {len(machines.with_file(name))} machines')
        check(f'enough pages of the {name} file are shared', len(found) > times * 2, len(found))
        picked += [(name, page) for page in spread(found, times)]
    if failures:
        return
    random.shuffle(picked)      # so that one layer after the other is never the order
    mended, refused = number('mended'), number('pages_lost')
    for name, page in picked:
        fail_page(page, tallies[name], spent)
    for name, tally in tallies.items():
        machines_with = len(machines.with_file(name))
        check(f'{name} file: each failed page was rebuilt and is right in all {machines_with} machines',
              tally.answers == {0} and tally.wrong == 0 and tally.failed >= times * 0.9 and tally.marked == tally.failed
              and tally.right >= tally.failed * machines_with * 0.9,
              f'{tally.failed} failed, {tally.skipped} no longer shared, {tally.wrong} wrong, {tally.own} times a machine had written there')
    done = sum(tally.failed for tally in tallies.values())
    check('the module counts the same', number('mended') - mended == done and number('pages_lost') == refused, f'{number("mended") - mended} rebuilt, {number("pages_lost") - refused} refused')
    numbers = [tally.layers for tally in tallies.values()]
    check('each file lies in a layer of its own', all(len(each) == 1 for each in numbers) and len(set.union(*numbers)) == 3, numbers)
    repairs = [each['mend'] for each in spent]
    slowest = max(spent, key=lambda each: each['mend'])
    print(f'     a repair took {statistics.median(repairs):.0f} us at the median; before that the page was looked for {statistics.median(each["find"] for each in spent):.0f} us')
    print(f'     the slowest repair took {slowest["mend"]:.0f} us, {slowest["wait"]:.0f} of them waiting for locks and {slowest["zap"]:.0f} unmapping')
    print(f'     pages somebody still held when they were unmapped: {number("elsewhere")}')


def still_right(machines, began):
    for name in NAMES:
        check(f'the {name} file is right in every machine that has it', all(file_right(each, name) for each in machines.with_file(name)))
    before = {each: counted(each) for each in machines.has}
    check('every machine checks its memory three more times and finds nothing wrong',
          all(waited(lambda: (counted(each) or (0,))[0] >= count[0] + 3, 60) and counted(each)[1] == 0 for each, count in before.items()))
    check('no machine was started again', {each: start_id(each) for each in machines.has} == began and None not in began.values())


def layer_goes(machines):
    """The third point and its machines go: its layer's spares must go too, and the others stay."""
    layers, spare = number('layers'), number('spare_pages')
    third = machines.with_file(NAMES[2])
    for copy in [copy for copy in machines.copies if copy.id in third]:
        machines.copies.remove(copy)
        del machines.has[copy.id], machines.process[copy.id]
        copy.end()
    vx('point', 'remove', machines.points.pop())
    check('the spares of a layer that is gone are gone too', waited(lambda: number('layers') < layers and number('spare_pages') < spare, 30),
          f'{layers} layers before and {number("layers")} now, {spare} spare pages before and {number("spare_pages")} now')
    before = number('mended')
    left = shared(machines, NAMES[0])
    check('pages of the layers that are left are still rebuilt', all(fail(page.frame) == 0 for page in spread(left, 20)) and number('mended') >= before + 20,
          number('mended') - before)
    check('and the file is right', all(file_right(each, NAMES[0]) for each in machines.has))


def broken_rule(machines):
    """A failure with the repair switched off: this test must notice."""
    page = shared(machines, NAMES[1])[0]
    told('mend', 0)
    check('without the repair the failure is answered too', fail(page.frame) == 0)
    check('and the file is then wrong in every machine that has it', not any(file_right(each, NAMES[1]) for each in machines.with_file(NAMES[1])))
    told('mend', 1)


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--times', type=int, default=100, help='pages of each file')
    options = options.parse_args()
    machines = Machines()
    check('failures are heard of', number('hooked') == 1)
    settled()
    before = held()
    try:
        machines.build()
        if not failures:
            run(machines, options.times)
    finally:
        told('spoil', 0)
        machines.end()
    check('nothing is left of the spares', waited(lambda: held() == before, 30), f'{before} before and {held()} now')
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def run(machines, times):
    said, began = len(kernel_says()), {each: start_id(each) for each in machines.has}
    check('every layer gets its spares by itself', settled(), f'{number("waiting")} still wait')
    data, spare = number('data_pages'), number('spare_pages')
    print(f'     {number("layers")} layers have spares: {spare} pages ({spare * PAGE >> 20} MiB) for {data} pages ({data * PAGE >> 20} MiB), {spare / data:.1%} more; '
          f'one layer took {number("longest_ns") / 1e6:.0f} ms at most, with the big lock held {number("locked_ns") / 1e3:.0f} us at most')
    check('at least three layers have spares', number('layers') >= 3)
    told('spoil', 1)
    fail_many(machines, times)
    still_right(machines, began)
    if not failures:
        layer_goes(machines)
        broken_rule(machines)
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])


if __name__ == '__main__':
    sys.exit(main())
