#!/usr/bin/env python3
"""Nobody switches the spares on or off: do they come with a layer, go with it, and keep to their limit?

Copies of a machine are started, a point is taken of each, and a copy is started of that. All are removed again, after a
time that differs: before a layer has its spares, while they are made, or after. In the end nothing may be left.

usage: sudo python3 module/repair/test_by_itself.py [--rounds 100]     (after build.sh and load.sh)"""
import argparse
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from test_layers import NAMES, PAGE, check, failures, file_right, held, settled, shared, trouble, Machines
from common import counted, kernel_says, make, whole
from splinter_mix import Copy, capture, start_id, vx, waited
from test_catch import fail
from test_repair import number, spread, told

AT_ONCE = 4


def one_round(point, which):
    """A copy, a point of it and a copy of that. True when both ran and had their memory right."""
    with Copy(point, f'turn-{which}') as one:
        later = capture(one.id, f'turn-{which}')
        try:
            time.sleep(random.choice((0, 0, 0.5, 1, 1.5)))
            with Copy(later, f'turn-{which}-next') as two:
                good = one.running and two.running and whole(one.id) and whole(two.id)
                time.sleep(random.choice((0, 0.3, 1)))
        finally:
            vx('point', 'remove', later)
    return good


def many_rounds(point, rounds):
    settled()
    before, made, given_up, began = held(), number('made'), number('given_up'), time.monotonic()
    with ThreadPoolExecutor(AT_ONCE) as pool:
        good = list(pool.map(lambda which: one_round(point, which), range(rounds)))
    check(f'{rounds} rounds, and every machine had its memory right', all(good), f'{good.count(True)} good, in {time.monotonic() - began:.0f} s')
    print(f'     meanwhile {number("made") - made} layers got spares, and {number("given_up") - given_up} left while theirs were made')
    check('layers got spares meanwhile', number('made') - made >= rounds // 10)
    check('and nothing of that is left', waited(lambda: held() == before, 30), f'{before} before and {held()} now')


def left_while_made(point, times=5):
    """A layer leaves in the middle of the making: it must be let go of, and the last to hold it is then our module."""
    settled()
    before, given_up = held(), number('given_up')
    told('linger_ms', 3000)
    caught = 0
    for which in range(times):
        with Copy(point, f'left-{which}') as copy:
            later = capture(copy.id, f'left-{which}')
            caught += bool(waited(lambda: number('making'), 5))
        vx('point', 'remove', later)
        check('its making is given up', waited(lambda: number('given_up') == given_up + which + 1, 10), number('given_up') - given_up)
    told('linger_ms', 0)
    check(f'{times} layers left while their spares were made', caught == times, caught)
    check('and nothing of them is left', waited(lambda: held() == before, 30), f'{before} before and {held()} now')


def soon(machine, point_of):
    """How long after a point was taken its layer has spares, in seconds."""
    made = number('made')
    point_of.append(capture(machine, 'soon'))
    began = time.monotonic()
    check('a new layer gets spares', waited(lambda: number('made') > made and number('waiting') == 0, 20))
    return time.monotonic() - began


def under_the_limit():
    """With a small limit the spares go, and the module says what has none. With room again they come back."""
    was, layers = int(told('limit_mib')), number('layers')
    told('limit_mib', 1)
    check('with a limit of 1 MiB the spares take no more than that', waited(lambda: number('spare_pages') * PAGE <= 1 << 20, 10), number('spare_pages'))
    settled_or_not = number('looks')
    waited(lambda: number('looks') > settled_or_not + 1, 10)
    check('and it says that layers have none', number('waiting') > 0, f'{number("waiting")} without, {number("layers")} with')
    check('with room again they come back', told('limit_mib', was) and settled() and number('layers') == layers, f'{number("layers")} of {layers}')


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--rounds', type=int, default=100)
    options = options.parse_args()
    machines, points, said = Machines(), [], len(kernel_says())
    check('failures are heard of', number('hooked') == 1)
    print(f'     the limit is {told("limit_mib")} MiB')
    settled()
    first = held()
    try:
        machines.first = machines.added(lambda: make('alone'), ())
        points.append(capture(machines.first, 'alone'))
        left_while_made(points[0])
        many_rounds(points[0], options.rounds)
        machines.end()
        machines = Machines()
        machines.build()
        began = {each: start_id(each) for each in machines.has}
        took = [soon(machines.first, points) for _ in range(5)]
        print(f'     a layer had its spares {statistics.median(took):.1f} s after its point was taken, {max(took):.1f} s at most')
        under_the_limit()
        if not failures:
            mended = number('mended')
            told('spoil', 1)
            check('pages are rebuilt after all that', all(fail(page.frame) == 0 for page in spread(shared(machines, NAMES[0]), 50)) and number('mended') >= mended + 50,
                  number('mended') - mended)
        check('the files are right in every machine', all(file_right(each, name) for name in NAMES for each in machines.with_file(name)))
        check('no machine found its memory wrong, or was started again', all((counted(each) or (0, 1))[1] == 0 for each in machines.has)
              and {each: start_id(each) for each in machines.has} == began)
    finally:
        told('spoil', 0)
        machines.end()
        for point in reversed(points):
            vx('point', 'remove', point)
    check('with all machines gone the spares are gone', waited(lambda: held() == first, 30), f'{first} before and {held()} now')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
