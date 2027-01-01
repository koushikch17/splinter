#!/usr/bin/env python3
"""Damages what a page is rebuilt from, and sees that a wrong page is never used and a lost one never read.

The pages that fail are of a file that no machine reads meanwhile. So all machines run on, and one of them reads the
file in the end: it may fail or end, but may never get something else than what was there.

usage: sudo python3 module/repair/test_refuses.py [--times 20]     (after build.sh and load.sh)"""
import argparse
import sys

from test_layers import NAMES, SIZE, Machines, check, failures, held, settled, shared, trouble, write_file
from common import counted, inside, kernel_says, make, whole
from splinter_mix import Copy, capture, start_id, waited
from test_catch import PAGE, content, fail, poisoned
from test_repair import PATTERN, group, number, told

NAME = NAMES[0]


def seen(page):
    """What the machines' monitors get at this place: the content, or None when Linux refuses it."""
    found = set()
    for process, address in page.places.items():
        try:
            found.add(content(process, address))
        except OSError:
            found.add(None)
    return found


def by_group(pages):
    groups = {}
    for page in pages:
        groups.setdefault(group(page.at // PAGE), []).append(page)
    return [pages for pages in groups.values() if len(pages) >= 4]


def refused(page, harm, what):
    """The page fails with something wrong in its group. It must be refused, and nobody may be given it."""
    mended, before = number('mended'), number('pages_lost')
    told('harm', harm)
    answer = fail(page.frame)
    told('harm', 0)
    got = seen(page)
    return (answer != 0 and number('mended') == mended and number('pages_lost') == before + 1 and poisoned(page.frame) and got == {None}) or print(
        f'     {what}: answer {answer}, {number("mended") - mended} rebuilt, {number("pages_lost") - before} refused, {len(got)} contents, pattern {any(PATTERN in each for each in got if each)}')


def rebuilt(page, was):
    return fail(page.frame) == 0 and seen(page) == {was}


def run(machines, times):
    began = {each: start_id(each) for each in machines.has}
    check('every layer has its spares', settled())
    groups = by_group(shared(machines, NAME))
    check('there are enough groups', len(groups) >= 4 * times, len(groups))
    if failures:
        return
    told('spoil', 1)
    parts = [groups[at * times:(at + 1) * times] for at in range(4)]
    was = {id(page): next(iter(page.contents().values())) for part in parts for pages in part for page in pages[:4]}

    good = [refused(pages[0], 1, 'a wrong spare') for pages in parts[0]]
    check(f'{times} times the spare was wrong: each page was refused, and no machine is given it', all(good), good.count(True))
    good = [refused(pages[1], 0, 'two lost') for pages in parts[0]]
    check(f'{times} times a second page of that group was lost: refused too', all(good), good.count(True))
    good = [refused(pages[0], 2, 'a wrong neighbour') for pages in parts[1]]
    check(f'{times} times a neighbour was wrong: each page was refused, and no machine is given it', all(good), good.count(True))

    spares = []
    for pages in parts[2]:
        first = rebuilt(pages[0], was[id(pages[0])])
        before, spare = number('spares_mended'), number('last_spare')
        answer = fail(spare)
        anew = answer == 0 and number('spares_mended') == before + 1 and poisoned(spare)
        spares.append(first and anew and rebuilt(pages[1], was[id(pages[1])]) and number('last_spare') != spare)
    check(f'{times} times the spare itself failed: it was made anew, and a page rebuilt from the new one is right', all(spares), spares.count(True))

    bare = []
    for pages in parts[3]:
        first = rebuilt(pages[0], was[id(pages[0])])
        told('harm', 2)
        answer = fail(number('last_spare'))
        told('harm', 0)
        bare.append(first and answer != 0 and refused(pages[1], 0, 'no spare') is True)
    check(f'{times} times the spare failed and a neighbour was wrong: no spare is made of that, and the next page is refused', all(bare), bare.count(True))
    print(f'     {number("mended")} pages and {number("spares_mended")} spares made anew, {number("pages_lost")} refused')

    counts = {each: counted(each) for each in machines.has}
    check('the machines run on and find nothing wrong', all(waited(lambda: (counted(each) or (0,))[0] >= count[0] + 3, 60) and counted(each)[1] == 0
                                                            for each, count in counts.items()) and all(whole(each) for each in counts))
    check('no machine was started again', {each: start_id(each) for each in machines.has} == began)
    asked_for(machines)


def sum_told(machine):
    """What the machine says of the file: its sum now and the one it should have. None when it does not answer."""
    said = (inside(machine, f'md5sum </m/{NAME} || echo failed; cat /m/{NAME}.want') or '').split()
    return (said[0], said[-2]) if len(said) == 4 else None


def asked_for(machines):
    """Machines reach for the lost pages: one reads them, one writes a byte to each page, and one is started from the point."""
    reads, writes, *others = machines.with_file(NAME)
    told_it = sum_told(reads)
    check('a machine that reads the lost pages gets no wrong data', told_it is None or told_it[0] in ('failed', told_it[1]), told_it)
    step = f'at=0; while [ $at -lt {SIZE << 20} ]; do printf x | dd of=/m/{NAME} bs=1 seek=$at conv=notrunc 2>/dev/null || exit 1; at=$((at+{PAGE})); done; echo through'
    check('one that writes to them does not get through as if nothing was wrong', inside(writes, step, 60) != 'through')
    with Copy(machines.points[0], 'refuses-late') as late:
        told_it = sum_told(late.id) if late.running else None
        check('nor does a new one from the same point get wrong data', told_it is None or told_it[0] in ('failed', told_it[1]), told_it)
        print(f'     now: the one that read {state(reads)}, the one that wrote {state(writes)}, the new one {state(late.id)}')
    check('the others run on with their memory right', all(whole(each) and counted(each)[1] == 0 for each in others))


def state(machine):
    return 'runs' if counted(machine) else 'has ended'


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--times', type=int, default=20)
    options = options.parse_args()
    machines, said = Machines(), len(kernel_says())
    settled()
    before = held()
    try:
        machines.first = machines.added(lambda: make('refuses'), NAMES[:1])
        write_file(machines.first, NAME)
        machines.points.append(capture(machines.first, 'refuses'))
        for which in range(3):
            machines.copy(0, f'refuses-{which}', NAMES[:1])
        if not failures:
            run(machines, options.times)
    finally:
        told('harm', 0)
        told('spoil', 0)
        machines.end()
    check('nothing is left of the spares', waited(lambda: held() == before, 30), f'{before} before and {held()} now')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
