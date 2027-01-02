#!/usr/bin/env python3
"""How long a search takes as it always was, and with --quick, on the same server and the same pair of points.

usage: proof/run.sh proof/fast.py [--rounds 5] [--sets main:4,quick:4,quick:8]     (after setup/install.sh)

Each round makes a new Envoy machine, lets Envoy issue 50320 happen in it, and searches once with each set. A set is
KIND:AT_ONCE or quick:AT_ONCE:WAITING. The sets take turns in being first. The time is that of the whole search, from
the two points to the certificate: reading and comparing the memories, the two plain copies, the search, the 24 copies
of the proof, the name of the word and the cleaning up. Each round ends with a heal of the running machine.

It fails when a set finds nothing, or other addresses than the first set of --sets did for the same pair. They must be
equal: when several words can cure and another one is found, that is a failure here too, and all are printed.
A copy is starved when the same question was answered with the first set and is void here."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
for folder in ('mixed', 'envoy', 'search'):
    sys.path.insert(0, os.path.join(ROOT, folder))
SPLINTER = os.path.join(ROOT, 'splinter')
CHECK = os.path.join(ROOT, 'envoy', 'health_envoy.py')
LIMIT = 5
began = time.monotonic()
failures = []


def say(*words):
    print(f'{time.monotonic() - began:5.0f} s', *words, flush=True)


def check(what, good, more=''):
    say('ok  ' if good else 'FAIL', what, more)
    if not good:
        failures.append(what)


def find_one(given):
    """One search with --quick, in a program of its own as `splinter find` is."""
    from find import find_quickly
    from names import fill
    from virtax_runner import point_id
    healthy, sick, at_once, waiting, folder = given
    numbered = []

    def listen(*words):
        say(*words)
        if 'by its number' in str(words[0]):
            numbered.append(str(words[0]).startswith('the word'))
    certificate, _ = find_quickly(healthy, sick, CHECK, 'envoy', int(at_once), LIMIT, record=folder, waiting=int(waiting) if waiting else None, say=listen)
    fill(certificate, point_id(sick))
    certificate['by number'] = numbered
    with open(f'{folder}/certificate.json', 'w') as file:
        json.dump(certificate, file)


def search(kind, at_once, waiting, points, folder):
    """The seconds of one search, its certificate, and how long its copies took."""
    if kind == 'main':
        order = [SPLINTER, 'find', *points, '--health', CHECK, '--case', 'envoy', '--limit', str(LIMIT), '--parallel', at_once,
                 '--out', f'{folder}/certificate.json', '--record', folder]
    else:
        order = [os.path.abspath(__file__), '--find', *points, at_once, waiting, folder]
    started = time.monotonic()
    subprocess.run([sys.executable, *order])
    took = time.monotonic() - started
    try:
        with open(f'{folder}/certificate.json') as file:
            certificate = json.load(file)
        with open(f'{folder}/copies.jsonl') as file:
            copies = [one for one in map(json.loads, file) if one['part'] != 'control']
    except OSError:
        return took, None, []
    return took, certificate, copies


def mean(numbers):
    return sum(numbers) / len(numbers) if numbers else 0


def middle(numbers):
    ordered = sorted(numbers)
    return (ordered[(len(ordered) - 1) // 2] + ordered[len(ordered) // 2]) / 2


def given_up(one):
    return one['why'].startswith('not waited for')


def outcomes(copies):
    """What came of each question that was waited for. Copies of the same question stand together."""
    seen = {}
    for one in copies:
        if not given_up(one):
            seen.setdefault((one['base'], json.dumps(one['take'])), []).append(one['outcome'])
    return seen


def place(copies, question):
    """Where a question stands among the answers, as they came."""
    return next(n + 1 for n, one in enumerate(copies) if (one['base'], json.dumps(one['take'])) == question and not given_up(one))


def again(points, question, more, times=16):
    """What comes of one question when it is asked again and again, 4 at once."""
    from find import RUNNER, Runner
    base, take = question[0], json.loads(question[1])
    with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
        runner = Runner([sys.executable, RUNNER, 'run', '--healthy', points[0], '--sick', points[1], '--cache', folder, '--health', CHECK, '--limit', str(LIMIT), '--parallel', '4', *more])
        try:
            with ThreadPoolExecutor(4) as pool:
                answers = list(pool.map(lambda _: runner.ask({'base': base, 'take': take}), range(times)))
        finally:
            runner.end()
    return dict(Counter(f'{one["outcome"]} {one["why"]}'.strip() for one in answers))


def one_round(number, sets, results):
    from envoy_machine import health, make, pair
    from splinter_mix import end, vx
    machine, points = make('fast'), []
    try:
        points += pair(machine, 'fast')
        found, asked, kept, unsure, papers = {}, {}, {}, [], tempfile.mkdtemp()
        turn = number % len(sets)
        for name in sets[turn:] + sets[:turn]:
            kind, at_once, waiting = (name.split(':') + [''])[:3]
            folder = f'{papers}/{name.replace(":", "-")}'
            os.mkdir(folder)
            took, certificate, copies = search(kind, at_once, waiting, points, folder)
            good = bool(certificate) and certificate['verdict'] == 'found'
            check(f'round {number + 1}, {name}: found and proved both ways', good)
            kept[name] = copies
            asked[name], dropped = outcomes(copies), sum(map(given_up, copies))
            void = [one['ms'] / 1000 for one in copies if one['outcome'] == 'void' and not given_up(one)]
            rest = [one['ms'] / 1000 for one in copies if one['outcome'] != 'void']
            say(f'      {took:.1f} s, {len(copies)} machines; {len(rest)} answered after {mean(rest):.2f} s each, {len(void)} void after {mean(void):.2f} s each, {dropped} not waited for')
            if copies and 'steps' in copies[0]:
                steps = [one['steps'] for one in copies if one['outcome'] != 'void']
                say('      of an answer:', ', '.join(f'{step} {mean([one.get(step, 0) for one in steps]) / 1000:.2f} s' for step in ('start', 'check', 'look')))
            late = max((one.get('queued', 0) for one in copies), default=0) / 1000
            if kind == 'quick':
                say(f'      the longest wait for a place: {late:.1f} s')
            results[name].append({'seconds': round(took, 1), 'machines': len(copies), 'void': len(void), 'answered': len(rest), 'not waited for': dropped, 'found': good,
                                  'by number': (certificate or {}).get('by number', [])})
            if good:
                found[name] = sorted(word['at'] for word in certificate['words'])
                last = f'{folder}/certificate.json'
        for name in sets:
            same = bool(found.get(sets[0])) and found.get(name) == found[sets[0]]
            check(f'round {number + 1}, {name}: the same words as {sets[0]}', same, [hex(at) for at in found.get(name, [])])
            both = [question for question in asked[name] if question in asked[sets[0]]]
            starved = [question for question in both if 'void' not in asked[sets[0]][question] and 'void' in asked[name][question]]
            better = [question for question in both if 'void' in asked[sets[0]][question] and 'void' not in asked[name][question]]
            # A sick copy called healthy, or a healthy one called sick, would be worse than one that says nothing.
            other = [question for question in both if (set(asked[name][question]) | set(asked[sets[0]][question])) >= {'sick', 'healthy'}]
            say(f'      {len(both)} questions were asked in both: {len(starved)} void only here, {len(better)} void only with {sets[0]}, {len(other)} sick in one and healthy in the other')
            for question in starved + better + other:
                answers = [[f'{one["outcome"]} {one["why"]}'.strip() for one in kept[which] if (one['base'], json.dumps(one['take'])) == question and not given_up(one)] for which in (sets[0], name)]
                say(f'       number {place(kept[sets[0]], question)} with {sets[0]} {answers[0]}, number {place(kept[name], question)} here {answers[1]}')
                if 'healthy' in asked[sets[0]][question] + asked[name][question]:
                    unsure.append(question)
            results[name][-1].update(both=len(both), starved=len(starved), better=len(better), other=len(other))
        # A group that cured in one search and not in another: is it the group, or the way it was asked?
        for question in list(dict.fromkeys(unsure))[:3]:
            for more in ([], ['--quick']):
                say(f'      the same question 16 times more, {" ".join(more) or "as it always was"}:', again(points, question, more))
        if found:
            subprocess.run([sys.executable, SPLINTER, 'heal', machine, '--certificate', last, '--health', CHECK, '--limit', str(LIMIT), '--undo', f'{papers}/undo.json'])
            check(f'round {number + 1}: the running machine is healed with the last certificate', health(machine)[0] == 'healthy')
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--sets', default='main:4,quick:4')
    parser.add_argument('--find', nargs=5, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.find:
        return find_one(options.find)
    sets = options.sets.split(',')
    for name in sets:
        kind, *numbers = name.split(':')
        if kind not in ('main', 'quick') or not 1 <= len(numbers) <= (1 if kind == 'main' else 2) or not all(one.isdigit() for one in numbers):
            parser.error(f'{name} is no set')
    results = {name: [] for name in sets}
    say(f'{os.cpu_count()} processors, {options.rounds} rounds, sets {sets}')
    for number in range(options.rounds):
        one_round(number, sets, results)
    print('\n| Set | Searches | Found | Seconds: median | worst | each | Machines: median | worst |\n|---|---|---|---|---|---|---|---|')
    for name, seen in results.items():
        seconds, machines = [one['seconds'] for one in seen], [one['machines'] for one in seen]
        print(f'| {name} | {len(seen)} | {sum(one["found"] for one in seen)} | {middle(seconds):.1f} | {max(seconds)} | {" ".join(map(str, seconds))} | {middle(machines):.0f} | {max(machines)} |')
    print('\n| Set | Void | of answered and void | Same questions as the first set | Void only here | Void only there | Sick in one, healthy in the other | Word found by its number |\n|---|---|---|---|---|---|---|---|')
    for name, seen in results.items():
        void, asked = sum(one['void'] for one in seen), sum(one['void'] + one['answered'] for one in seen)
        both, starved, better, other = (sum(one[what] for one in seen) for what in ('both', 'starved', 'better', 'other'))
        numbered = [good for one in seen for good in one['by number']]
        print(f'| {name} | {void} | {asked} | {both} | {starved} | {better} | {other} | {f"{sum(numbered)} of {len(numbered)}" if numbered else "-"} |')
    print('result', json.dumps({'processors': os.cpu_count(), 'results': results}))
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
