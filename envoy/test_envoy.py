#!/usr/bin/env python3
"""Envoy issue 50320 on a real virtax: found from two points, checked both ways, healed while it runs.

usage: sudo -E env PATH=$PATH python3 envoy/test_envoy.py [--at-once 6] [--cpus 2] [--more 100 --out result.json]     (after: . ~/splinter.env)

The search is given the two points and the health check. It does not know what the bug is.
--more N also tries N other words, and breaks and heals the running machine N times."""
import argparse
import itertools
import json
import os
import random
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import health_envoy
from envoy_machine import health, make, pair, tool, trigger
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'search'))
from search import pieces, search_proved
from splinter_mix import WORD, Copy, Failed, capture, differing, end, memory_of, start_id, vx, waited

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'heal'))
from safe_heal import Refused, heal, options_of, safe_heal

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
    options.add_argument('--more', type=int, default=0)
    options.add_argument('--cpus', type=int, default=1)
    options.add_argument('--out')
    options = options.parse_args()
    at_once = options.at_once
    machine, points = make(cpus=options.cpus), []
    try:
        tool(machine, 'set', 'before', 'kept')
        programs = tool(machine, 'ids')
        points += pair(machine)
        say('captured healthy, then sick:', *points)
        result = run(machine, *points, programs, at_once, options.more) or {}
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    say(f'{len(failures)} failed: {failures}' if failures else 'all good')
    if options.out:
        with open(options.out, 'w') as file:
            json.dump({**result, 'seconds': round(time.monotonic() - started), 'failed': failures}, file)
    return bool(failures)


def run(machine, healthy, sick, programs, at_once, more):
    h, s = memory_of(healthy, 'envoy-memory'), memory_of(sick, 'envoy-memory')
    pages = differing(h, s)
    words = [at for page in pages.values() for at in page]
    say(f'{len(pages)} pages and {len(words)} words differ')
    numbers, began = itertools.count(), start_id(machine)

    def trial(point, memory, changed):
        try:
            with Copy(point, f'envoy-copy-{next(numbers)}', pieces(changed, memory), wait=10) as copy:
                outcome, why = health(copy.id, 5) if copy.running else ('void', '')
                if outcome != 'void' and start_id(copy.id) != began:
                    return 'void'      # its Linux crashed and started again: that is no cure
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

    def proves(words):
        return all_of([(sick, h, words)] * TIMES) == {'healthy': TIMES} and all_of([(healthy, s, words)] * TIMES) == {'sick': TIMES}

    found, _ = search_proved(pages, lambda changed: trial(sick, h, changed), proves, at_once, say=say,
                             values=lambda at: [int.from_bytes(memory[at:at + WORD], 'little') for memory in (s, h)])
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
    other_ways(machine, healthy)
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
    time.sleep(0.5)
    room = tool(machine, 'room')
    check('the count is exact again: with one client connected, 49 more are let in and no 50th', room == '49', room)
    check('the client connected since before the bug still is', tool(machine, 'held', 'PING') == '+PONG')
    kept = later_kept(machine)
    check('what was stored after the healthy point is there', kept == 20 and tool(machine, 'get', 'before') == 'kept', f'{kept} of 20')
    check('no program was restarted', tool(machine, 'ids') == programs, programs)
    result = {'pages': len(pages), 'words': len(words), 'found': [{'at': at, 'sick': number(s, at), 'healthy': number(h, at)} for at in found]}
    if more:
        chosen = random.Random(1).sample([word for word in words if word not in found], more)
        seen = all_of([(sick, h, [word]) for word in chosen])
        check(f'{more} other words, each alone in a sick machine: none cures', seen['healthy'] == 0, dict(seen))
        result.update(other_words=dict(seen), heals=heal_often(machine, h, s, found, programs, more))
    return result


def later_kept(machine):
    return sum(tool(machine, 'get', f'later{n}') == f'new{n}' for n in range(20))


def other_ways(machine, healthy):
    """What a restart of Envoy and a return to the healthy point do, tried on copies."""
    now = capture(machine, 'envoy-now')
    try:
        with Copy(now, 'envoy-restart') as copy:
            took, client = tool(copy.id, 'restart'), tool(copy.id, 'held', 'PING')
            check('a restart of Envoy cures it too, but ends the connection', health(copy.id)[0] == 'healthy' and client != '+PONG',
                  f'{took} ms without service, the client gets {client}, {later_kept(copy.id)} of 20 later values are there')
        with Copy(healthy, 'envoy-back') as copy:
            kept = later_kept(copy.id)
            check('the healthy point serves, but what was stored later is gone', health(copy.id)[0] == 'healthy' and kept == 0, f'{kept} of 20 later values are there')
            room = tool(copy.id, 'room')
            check('a healthy machine with one client lets in 49 more, and no 50th', room == '49', room)
    finally:
        vx('point', 'remove', now)


def heal_often(machine, h, s, found, programs, times):
    """Writes the sick value into the running machine and heals it, again and again. One client stays connected."""
    worse = [(at, number(h, at), number(s, at)) for at in found]
    better = [(at, number(s, at), number(h, at)) for at in found]
    good, kept, held = 0, 0, []
    for _ in range(times):
        broke = heal(machine, worse) is not None and health(machine)[0] == 'sick'
        took = heal(machine, better)
        good += broke and took is not None and health(machine)[0] == 'healthy'
        kept += tool(machine, 'held', 'PING') == '+PONG'
        held.append((took or 0) / 1000)
    held.sort()
    check(f'broken and healed while it runs, {times} times', good == times, f'{good}, held for {held[len(held) // 2]:.1f} ms at the median, {held[-1]:.1f} at most')
    check('the client was connected all the time, and no program was restarted', kept == times and tool(machine, 'ids') == programs, f'{kept} answers')
    return {'times': times, 'good': good, 'client_answers': kept, 'held_ms': held}


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_envoy: {failed}')
