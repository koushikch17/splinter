#!/usr/bin/env python3
"""Envoy issue 50320 on a real virtax: found from two points, checked both ways, healed while it runs.

usage: sudo -E env PATH=$PATH python3 envoy/test_envoy.py [--at-once 6]     (after: . ~/splinter.env)

The search is given the two points and the health check. It does not know what the bug is."""
import argparse
import itertools
import os
import random
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import health_envoy
from envoy_machine import health, make, pair, tool, trigger
from search import pieces, search
from splinter_mix import WORD, Copy, Failed, differing, end, memory_of, vx, waited

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'heal'))
from safe_heal import Refused, options_of, safe_heal

TIMES = 8
failures = []
started = time.monotonic()


def say(*words):
    print(f'{time.monotonic() - started:4.0f} s', *words, flush=True)


def check(what, good, more=''):
    say('ok  ' if good else 'FAIL', what, more)
    if not good:
        failures.append(what)


def number(memory, at):
    return f'{int.from_bytes(memory[at:at + WORD], "little"):016x}'


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--at-once', type=int, default=6)
    at_once = options.parse_args().at_once
    machine, points = make(), []
    try:
        tool(machine, 'set', 'before', 'kept')
        programs = tool(machine, 'ids')
        points += pair(machine)
        say('captured healthy, then sick:', *points)
        run(machine, *points, programs, at_once)
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    say(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def run(machine, healthy, sick, programs, at_once):
    h, s = memory_of(healthy, 'envoy-memory'), memory_of(sick, 'envoy-memory')
    pages = differing(h, s)
    words = [at for page in pages.values() for at in page]
    say(f'{len(pages)} pages and {len(words)} words differ')
    numbers = itertools.count()

    def trial(point, memory, changed):
        try:
            with Copy(point, f'envoy-copy-{next(numbers)}', pieces(changed, memory), wait=10) as copy:
                outcome, why = health(copy.id, 5) if copy.running else ('void', '')
                return 'died' if 'programs run' in why else outcome
        except Failed:
            return 'void'

    def all_of(asked):
        with ThreadPoolExecutor(at_once) as pool:
            return Counter(pool.map(lambda one: trial(*one), asked))

    seen = all_of([(healthy, h, [])] * TIMES)
    check(f'plain copies of the healthy machine serve, {TIMES} of {TIMES}', seen == {'healthy': TIMES}, dict(seen))
    seen = all_of([(sick, s, [])] * TIMES)
    check(f'plain copies of the sick machine do not, {TIMES} of {TIMES}', seen == {'sick': TIMES}, dict(seen))

    found = search(pages, lambda changed: trial(sick, h, changed), at_once, say=say)
    check('the search finds a cure', bool(found))
    if not found:
        return
    for at in found:
        say(f'     word {at:#x}: sick {number(s, at)}, healthy {number(h, at)}')

    # Both ways, and other words of the same count.
    others = [random.Random(n).sample([word for word in words if word not in found], len(found)) for n in range(TIMES)]
    seen = all_of([(sick, h, found)] * TIMES)
    check(f'the healthy value cures the sick machine, {TIMES} of {TIMES}', seen == {'healthy': TIMES}, dict(seen))
    seen = all_of([(healthy, s, found)] * TIMES)
    check(f'the sick value breaks the healthy machine, {TIMES} of {TIMES}', seen == {'sick': TIMES}, dict(seen))
    seen = all_of([(sick, h, other) for other in others])
    check('other words cure nothing', seen['healthy'] == 0, dict(seen))

    # The machine itself, which has been sick all this time.
    check('the running machine is still sick', health(machine)[0] == 'sick')
    for n in range(20):
        tool(machine, 'set', f'later{n}', f'new{n}')
    # The bug comes once more while the first copy is practised on, so the count moves and the first try must fail.
    again = [True]

    def moving(one, limit):
        answer = health_envoy.check(one, limit)
        if one.id != machine and answer[0] == 'healthy' and again:
            again.clear()
            trigger(machine)
        return answer
    undo = tempfile.mkdtemp() + '/undo.json'
    options = options_of([machine, '--words', '-', '--health', '-', '--undo', undo])
    try:
        done = safe_heal(machine, [(at, number(s, at), number(h, at)) for at in found], moving, options, 'envoy-heal-')
    except (Refused, Failed) as wrong:
        done = {'why': str(wrong)}
    check('it is healed while it runs, after the same heal cured a fresh copy', done.get('healed') is True, done.get('why', ''))
    check('the count moved during the first try, so nothing was written and it tried again', done.get('tries') == 2 and done.get('changed') == found,
          [f'{word["was"]} -> {word["now"]}' for word in done.get('words', [])])
    say(f'     held for {done.get("held_us", 0) / 1000:.1f} ms')
    check('it serves again', waited(lambda: health(machine)[0] == 'healthy', 5) and all(health(machine)[0] == 'healthy' for _ in range(10)))
    check('the client connected since before the bug still is', tool(machine, 'held', 'PING') == '+PONG')
    kept = sum(tool(machine, 'get', f'later{n}') == f'new{n}' for n in range(20))
    check('what was stored after the healthy point is there', kept == 20 and tool(machine, 'get', 'before') == 'kept', f'{kept} of 20')
    check('no program was restarted', tool(machine, 'ids') == programs, programs)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_envoy: {failed}')
