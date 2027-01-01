#!/usr/bin/env python3
"""Why do large sets of harmless words kill a machine, and which choice of words is survived more often?

It makes the machine of search/test_two_words.py, asks about small groups as the search does, and then tries large sets
that are chosen in different ways. It knows the words that cure, which the search does not, and uses that only to count.

usage: sudo -E env PATH=$PATH python3 measure/sets.py [--out FILE]     (after: . ~/splinter.env)"""
import argparse
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'search'), os.path.join(HERE, '..', 'mixed')]
from find import Runner
from search import address
from splinter_mix import capture, differing, disk_from, end, memory_of, vx
from test_two_words import BAD, CHECK, GOOD, IMAGE, PROGRAM, SET

RUNNER = os.path.join(HERE, '..', 'mixed', 'virtax_runner.py')
TRIES = 24


def pair_of_points():
    source = vx('machine', 'create', disk_from(IMAGE, 'sets-test'), '--name', 'sets-test', '--cpus', '1', '--memory', '256M', '--wait',
                '--', 'sh', '-c', PROGRAM.replace('{all}', '0 1'))['id']
    time.sleep(2)
    points = [capture(source, 'sets-healthy')]
    vx('machine', 'exec', source, '--', 'sh', '-c', SET.format(all='0 1', letters='B' * 8))
    time.sleep(1)
    return source, [*points, capture(source, 'sets-sick')]


class Asked:
    """What the small groups said, page by page."""
    def __init__(self, runner, pages, values):
        self.runner, self.values, self.began = runner, values, time.monotonic()
        self.pages = [kept for kept in ([at for at in page if not any(map(address, values[at]))] for page in pages) if kept]
        self.seen, self.alone = defaultdict(Counter), defaultdict(Counter)
        self.cure = {at for page in self.pages for at in page if values[at] == (BAD, GOOD)}

    def outcomes(self, groups):
        with ThreadPoolExecutor(6) as pool:
            return ['dead' if outcome in ('void', 'died') else outcome for outcome in pool.map(self.runner.trial, groups)]

    def small(self, size, seed):
        order = list(range(len(self.pages)))
        if seed:
            random.Random(seed).shuffle(order)
        groups = [order[at:at + size] for at in range(0, len(order), size)]
        said = self.outcomes([[at for which in group for at in self.pages[which]] for group in groups])
        for group, outcome in zip(groups, said):
            for which in group:
                (self.alone if size == 1 else self.seen)[which][outcome] += 1
        self.tell(f'{len(groups)} groups of {size}', Counter(said))

    def large(self, name, chosen, share):
        """Sets with a share of the chosen pages, other ones each time."""
        sets = [[at for which in chosen if random.Random(f'{name} {share} {n} {which}').random() < share for at in self.pages[which]] for n in range(TRIES)]
        said = self.outcomes(sets)
        both = sum(self.cure <= set(one) for one in sets)
        self.tell(f'{name}, {len(chosen)} pages, {share:.0%} of them each time', {**Counter(said), 'sets with both words': both})
        return {'name': name, 'pages': len(chosen), 'share': share, 'both words in': both, **Counter(said)}

    def tell(self, what, said):
        print(f'{time.monotonic() - self.began:5.0f} s  {what}: {dict(said)}', flush=True)


def measure(asked):
    print(f'{len(asked.pages)} pages with words that hold no address; the words that cure are {[hex(at) for at in sorted(asked.cure)]}')
    for size, seed in ((8, 0), (8, 1), (4, 2), (1, 0), (1, 0)):
        asked.small(size, seed)
    every = range(len(asked.pages))
    alone = {which: asked.alone[which] for which in every}
    changing = sum(len(said) > 1 for said in alone.values())
    print(f'      alone, twice: {sum(said["dead"] == 2 for said in alone.values())} pages killed both times, {changing} once')
    harmless = [which for which in every if asked.seen[which]['sick'] or asked.seen[which]['healthy']]
    never = [which for which in every if not alone[which]['dead']]
    ways = {'harmless in any small group, as now': harmless,
            'and did not kill alone': [which for which in harmless if which in set(never)],
            'did not kill alone, and died in no more than one group': [which for which in never if asked.seen[which]['dead'] <= 1]}
    return [asked.large(name, chosen, share) for name, chosen in ways.items() for share in (0.25, 0.5, 0.75)]


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--out')
    options = options.parse_args()
    source, points = pair_of_points()
    runner = None
    try:
        healthy, sick = memory_of(points[0], 'sets-memory-1'), memory_of(points[1], 'sets-memory-2')
        pages = list(differing(healthy, sick).values())
        values = {at: tuple(int.from_bytes(memory[at:at + 8], 'little') for memory in (sick, healthy)) for page in pages for at in page}
        runner = Runner([sys.executable, RUNNER, 'run', '--healthy', points[0], '--sick', points[1], '--health', CHECK, '--parallel', '6', '--limit', '5'])
        found = measure(Asked(runner, pages, values))
    finally:
        if runner:
            runner.end()
        end(source)
        for point in points:
            vx('point', 'remove', point)
    if options.out:
        with open(options.out, 'w') as file:
            json.dump(found, file, indent=1)


if __name__ == '__main__':
    main()
