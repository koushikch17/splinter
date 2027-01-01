#!/usr/bin/env python3
"""virtax issue 3139 in virtax 0.1.28's own speaker: found from two points, checked both ways, healed while it runs.

usage: sudo -E env PATH=$PATH python3 speaker/test_speaker.py [--at-once 4]     (after: . ~/splinter.env, speaker/get-speaker.sh)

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

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ('search', 'heal'):
    sys.path.insert(0, os.path.join(HERE, '..', folder))
import health_speaker
from speaker_machine import health, make, pair, tool
from safe_heal import Refused, options_of, safe_heal
from search import pieces, search_proved
from splinter_mix import WORD, Copy, Failed, differing, end, memory_of, start_id, vx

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
    options.add_argument('--at-once', type=int, default=4)
    at_once = options.parse_args().at_once
    machine, points = make(), []
    try:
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
    h, s = memory_of(healthy, 'speaker-memory'), memory_of(sick, 'speaker-memory')
    pages = differing(h, s)
    words = [at for page in pages.values() for at in page]
    say(f'{len(pages)} pages and {len(words)} words differ')
    numbers, began = itertools.count(), start_id(machine)

    def trial(point, memory, changed):
        try:
            with Copy(point, f'speaker-copy-{next(numbers)}', pieces(changed, memory), wait=10) as copy:
                outcome, why = health(copy.id, 15) if copy.running else ('void', '')
                if outcome != 'void' and start_id(copy.id) != began:
                    return 'void'      # its Linux crashed and started again: that is no cure
                return 'died' if 'programs run' in why else outcome
        except Failed:
            return 'void'

    def all_of(asked):
        with ThreadPoolExecutor(at_once) as pool:
            return Counter(pool.map(lambda one: trial(*one), asked))

    seen = all_of([(healthy, h, [])] * TIMES)
    check(f'plain copies of the healthy machine carry, {TIMES} of {TIMES}', seen == {'healthy': TIMES}, dict(seen))
    seen = all_of([(sick, s, [])] * TIMES)
    check(f'plain copies of the sick machine do not, {TIMES} of {TIMES}', seen == {'sick': TIMES}, dict(seen))
    if failures:
        return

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
    before = tool(machine, 'state')
    check('the running machine is still sick', health(machine)[0] == 'sick', before)
    options = options_of([machine, '--words', '-', '--health', '-', '--undo', tempfile.mkdtemp() + '/undo.json', '--limit', '15'])
    try:
        done = safe_heal(machine, [(at, number(s, at), number(h, at)) for at in found], health_speaker.check, options, 'speaker-heal-')
    except (Refused, Failed) as wrong:
        done = {'why': str(wrong)}
    check('it is healed while it runs, after the same heal cured a fresh copy', done.get('healed') is True,
          done.get('why') or f'try {done["tries"]}, held for {done["held_us"] / 1000:.1f} ms')
    after = tool(machine, 'state')
    check('the route the switch told before is installed now', 'route 0' in (before or '') and 'route 1' in (after or ''), after)
    check('new routes are installed again', all(health(machine)[0] == 'healthy' for _ in range(5)))
    check('no program was restarted', bool(programs) and tool(machine, 'ids') == programs, programs)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_speaker: {failed}')
