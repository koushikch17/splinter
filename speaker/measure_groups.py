#!/usr/bin/env python3
"""How often the groups of the search that hold the speaker's cure do cure, and how often they would with other neighbours.

usage: sudo -E env PATH=$PATH python3 speaker/measure_groups.py [--at-once 4]

The cure is known here, so nothing is searched. The groups are those that the search would try."""
import argparse
import itertools
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import test_speaker
from speaker_machine import health, make, pair
from search import address, pieces, search
from splinter_mix import Copy, Failed, differing, end, memory_of, start_id, vx

say, number = test_speaker.say, test_speaker.number
CURE = ('0000010100000008', '0001010100000008')
SHUFFLES = 16


def rounds(pages, values):
    """Every round of the search with its groups, when each group stays sick."""
    asked, found = [], []

    def told(line):
        found.append((line.split(': ')[0], list(asked)))
        asked.clear()
    search(pages, lambda group: asked.append(group) or 'sick', 1, say=told, values=values)
    return [(name, groups) for name, groups in found if 'groups' in name]


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--at-once', type=int, default=4)
    at_once = options.parse_args().at_once
    machine, points = make(), []
    try:
        points += pair(machine)
        healthy, sick = points
        began = start_id(machine)
    finally:
        end(machine)
    try:
        h, s = memory_of(healthy, 'speaker-memory'), memory_of(sick, 'speaker-memory')
        pages, numbers = differing(h, s), itertools.count()
        known = {at: (int(number(s, at), 16), int(number(h, at), 16)) for page in pages.values() for at in page}
        say(f'{len(pages)} pages and {len(known)} words differ')

        def trial(changed):
            try:
                with Copy(sick, f'speaker-copy-{next(numbers)}', pieces(changed, h), wait=10) as copy:
                    outcome, why = health(copy.id, 15) if copy.running else ('void', copy.why)
                    if outcome != 'void' and start_id(copy.id) != began:
                        return 'void: started again'
                    return 'died: ' + why if 'programs run' in why else outcome + (': ' + why[-120:] if why else '')
            except Failed as failed:
                return f'void: {failed}'[:120]

        with ThreadPoolExecutor(at_once) as pool:
            def times(words, count):
                return dict(Counter(pool.map(trial, [words] * count)))

            def show(what, groups):
                say(f'{what}: {dict(Counter(answer.split(":")[0] for answer in pool.map(trial, groups)))}')

            cures = [at for at in known if (number(s, at), number(h, at)) == CURE]
            for at in cures:
                say(f'{at:#x} alone: {times([at], 8)}')
            # The same words with other neighbours: the pages that differ, in another order each time.
            kinds = {'no address in them': lambda at: address(known[at][0]) or address(known[at][1]), 'no address put in': lambda at: address(known[at][1])}
            for at in cures[:1]:
                for name, groups in rounds(pages, known.get):
                    group = next((group for group in groups if at in group), None)
                    say(f'{name}: {trial(group) if group else "it is in no group"}')
                for kind, leaves_out in kinds.items():
                    left = [words for words in ([at for at in page if not leaves_out(at)] for page in pages.values()) if words]
                    for size in (8, 4):
                        groups = []
                        for seed in range(SHUFFLES):
                            mixed = random.Random(seed).sample(left, len(left))
                            groups += [sum(mixed[n:n + size], []) for n in range(0, len(mixed), size) if any(at in page for page in mixed[n:n + size])]
                        show(f'{kind}, {size} pages in another order, {len(left) // size + 1} groups', groups)
                    # Each word by itself in another order, in groups as large as those of 4 pages.
                    words, groups = [word for page in left for word in page], []
                    size = len(words) * 4 // len(left) + 1
                    for seed in range(SHUFFLES):
                        mixed = random.Random(seed).sample(words, len(words))
                        place = mixed.index(at) // size * size
                        groups.append(mixed[place:place + size])
                    show(f'{kind}, {size} words in another order, {len(words) // size + 1} groups', groups)
    finally:
        for point in points:
            vx('point', 'remove', point)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'measure_groups: {failed}')
