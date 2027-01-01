#!/usr/bin/env python3
"""Measures how large a set of healthy words a sick machine survives. It looks for no cure and proves nothing.

usage: sudo -E env PATH=$PATH python3 search/measure.py FAULT|envoy [--parallel 4]"""
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ('', '../mixed', '../faults', '../envoy'):
    sys.path.insert(0, os.path.join(HERE, folder))
from find import Runner
from search import address
from splinter_mix import end, vx

RUNNER = os.path.join(HERE, '..', 'mixed', 'virtax_runner.py')
began = time.monotonic()


def say(*words):
    print(f'{time.monotonic() - began:4.0f} s ', *words, flush=True)


def measure(pair, runner):
    pages = [page['words'] for page in pair['pages']]
    words = sum(pages, [])
    values = {}
    for n in range(0, len(words), 5000):
        values.update((one['at'], (int(one['sick'], 16), int(one['healthy'], 16))) for one in runner.ask({'values': words[n:n + 5000]})['values'])
    neither = [found for page in pages if (found := [at for at in page if not address(values[at][0]) and not address(values[at][1])])]
    new = [found for page in pages if (found := [at for at in page if not address(values[at][1])])]
    say(f'{len(pages)} pages, {len(words)} words; no address in them: {len(neither)} pages, {sum(map(len, neither))} words; none put in: {sum(map(len, new))} words')

    def ask(groups):
        with ThreadPoolExecutor(runner.ready['parallel']) as pool:
            return list(pool.map(lambda group: runner.trial(sum(group, [])), groups))

    for name, chosen in (('no address in them', neither), ('no address put in', new), ('all', pages)):
        for parts in (1, 2, 4, 8, 16, 32, 64):
            groups = [chosen[n * len(chosen) // parts:(n + 1) * len(chosen) // parts] for n in range(parts)]
            say(f'{name}, 1/{parts} of the pages: {" ".join(ask(groups * 3 if parts == 1 else groups))}')
    groups = [neither[n:n + 8] for n in range(0, len(neither), 8)]
    outcomes = ask(groups)
    say('8 pages, no address in them:', dict(Counter(outcomes)))
    alive = sum((group for group, outcome in zip(groups, outcomes) if outcome == 'sick'), [])
    for share in (1, 2, 4):
        sets = [random.Random(n).sample(alive, len(alive) // share) for n in range(4)]
        say(f'1/{share} of the {len(alive)} pages that were sick in groups of 8, other pages each time: {" ".join(ask(sets))}')
    groups = [[page] for group, outcome in zip(groups, outcomes) if outcome != 'sick' for page in group]
    outcomes = ask(groups)
    say('the pages of the other groups, one at a time:', dict(Counter(outcomes)))
    more = alive + [group[0] for group, outcome in zip(groups, outcomes) if outcome == 'sick']
    say(f'the {len(more)} pages that were sick in either:', *ask([more] * 4))


def main():
    what, parallel = sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else '4'
    if what == 'envoy':
        from envoy_machine import make, pair
        health, arguments = '../envoy/health_envoy.py', ()
    else:
        from fault_machine import make, pair
        health, arguments = '../faults/health_redis.py', (what,)
    machine, points = make('words-measure'), []
    try:
        points += pair(machine, *arguments, 'words-measure')
        with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
            asked = ['--healthy', points[0], '--sick', points[1], '--cache', folder, '--name', 'words-copy']
            subprocess.run([sys.executable, RUNNER, 'pair', *asked, '--case', what, '--out', f'{folder}/pair.json'], check=True)
            runner = Runner([sys.executable, RUNNER, 'run', *asked, '--health', os.path.join(HERE, health), '--parallel', parallel, '--limit', '8'])
            try:
                with open(f'{folder}/pair.json') as file:
                    measure(json.load(file), runner)
            finally:
                runner.end()
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


if __name__ == '__main__':
    sys.exit(main())
