#!/usr/bin/env python3
"""Records one whole run of Splinter on a real bug, with every copy that was tried, for judge/recount and judge/page.

usage: sudo -E env PATH=$PATH python3 judge/records/record.py envoy|speaker --out FOLDER

1. Makes the machine, saves it healthy, lets the bug happen, saves it sick.
2. `splinter find --record` looks for the words; `splinter heal` heals the running machine.
3. Asks more copies, so that somebody can search by hand in the record: blocks of pages, single pages, and every word
   of the page that holds the cure. What is asked does not depend on the answer of the search, but for that last page.
4. judge/recount checks the record, and makes the cure again with a check of its own."""
import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.join(HERE, '..', '..')
for folder in ('mixed', 'envoy', 'speaker', 'search', 'heal'):
    sys.path.insert(0, os.path.join(TOP, folder))
from find import Runner
from search import address
from splinter_mix import end, start_id, vx

RUNNER = os.path.join(TOP, 'mixed', 'virtax_runner.py')
SPLINTER = os.path.join(TOP, 'splinter')
LATER = 'values stored after the healthy point, and there'
TILE = 8          # pages in the smallest block, as in the first round of the search
began = time.monotonic()


def say(*words):
    print(f'{time.monotonic() - began:5.0f} s', *words, flush=True)


def envoy():
    from envoy_machine import health, make, pair, tool
    return {'make': make, 'pair': pair, 'health': health, 'check': os.path.join(TOP, 'envoy', 'health_envoy.py'), 'limit': 5, 'tool': tool,
            'later': lambda machine: {LATER: sum(tool(machine, 'set', f'later{n}', f'new{n}') == '+OK' for n in range(20))},
            'kept': lambda machine: {'the client connected since before the bug gets': tool(machine, 'held', 'PING'),
                                     LATER: sum(tool(machine, 'get', f'later{n}') == f'new{n}' for n in range(20))}}


def speaker():
    from speaker_machine import health, make, pair, tool
    return {'make': make, 'pair': pair, 'health': health, 'check': os.path.join(TOP, 'speaker', 'health_speaker.py'), 'limit': 15, 'tool': tool,
            'later': lambda machine: {},
            'kept': lambda machine: {'the session to the switch is up': 'session 1' in (tool(machine, 'state') or '')}}


def look(case, machine):
    return {'health': case['health'](machine)[0], 'start_id': start_id(machine), 'programs': case['tool'](machine, 'ids')}


def words_of(path):
    """{page: [(address, sick, healthy)]}, as the runner wrote it down."""
    pages = {}
    with gzip.open(path, 'rt') as file:
        for line in file:
            one = line.split()
            if one[0] == 'page':
                page = int(one[1], 16)
                pages[page] = []
            else:
                pages[page].append((page + int(one[0], 16), int(one[1], 16), int(one[2], 16)))
    return pages


def ask_more(case, points, folder, found, parallel):
    """Blocks of 8, 16, 32 ... pages, all pages alone, and each word of the page with the cure. As in the first
    round of the search, words that look like an address are left out: most machines die of them."""
    pages = {page: [at for at, sick, healthy in words if not address(sick) and not address(healthy)] for page, words in words_of(f'{folder}/words.txt.gz').items()}
    pages = {page: words for page, words in pages.items() if words}
    order, asked = list(pages), []
    size = TILE
    while size < 2 * len(order):
        asked += [{'kind': 'block', 'size': size, 'first': at // size, 'base': 'sick', 'words': sum((pages[page] for page in order[at:at + size]), [])} for at in range(0, len(order), size)]
        size *= 2
    asked += [{'kind': 'page', 'size': 1, 'first': n, 'base': 'sick', 'words': pages[page]} for n, page in enumerate(order)]
    for at in found:
        home = at // 4096 * 4096
        asked += [{'kind': 'word', 'size': 0, 'first': word, 'base': base, 'words': [word]} for base in ('sick', 'healthy') for word in pages.get(home, [at])]
        block = order.index(home) // TILE * TILE if home in order else 0
        asked += [{'kind': 'page', 'size': 1, 'first': n, 'base': 'healthy', 'words': pages[order[n]]} for n in range(block, min(block + TILE, len(order)))]
    asked += [{'kind': 'block', 'size': TILE, 'first': at // TILE, 'base': 'healthy', 'words': sum((pages[page] for page in order[at:at + TILE]), [])} for at in range(0, len(order), TILE)]
    say(f'{len(asked)} copies are asked besides')
    with tempfile.TemporaryDirectory(dir='/var/tmp') as place:
        runner = Runner([sys.executable, RUNNER, 'run', *points, '--cache', '/var/tmp/record-memory', '--health', case['check'], '--limit', str(case['limit']),
                         '--parallel', str(parallel), '--record', place], 600)
        with ThreadPoolExecutor(parallel) as pool:
            for n, _ in enumerate(pool.map(lambda one: runner.trial(one['words'], one['base'], f'{one["kind"]} {one["size"]} {one["first"]}'), asked)):
                if n % 200 == 199:
                    say(f'  {n + 1} of them')
        runner.end()
        shutil.copy(f'{place}/copies.jsonl', f'{folder}/more.jsonl')
    return len(asked)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('case', choices=['envoy', 'speaker'])
    parser.add_argument('--out', required=True)
    parser.add_argument('--recount', default='/tmp/recount', help='the checker: rustc -O -o /tmp/recount judge/recount/recount.rs')
    parser.add_argument('--parallel', type=int, default=4)
    parser.add_argument('--no-more', action='store_true', help='asks no copies besides')
    options = parser.parse_args()
    case, folder = {'envoy': envoy, 'speaker': speaker}[options.case](), options.out
    os.makedirs(folder, exist_ok=True)
    machine, pair = case['make']('record'), []
    try:
        pair += case['pair'](machine, 'record')
        say('saved healthy and sick')
        # Splinter itself, asked as anybody would ask it.
        subprocess.run([sys.executable, SPLINTER, 'find', *pair, '--health', case['check'], '--case', options.case, '--limit', str(case['limit']),
                        '--parallel', str(options.parallel), '--out', f'{folder}/certificate.json', '--record', folder], check=True)
        with open(f'{folder}/certificate.json') as file:
            claim = json.load(file)
        pages = words_of(f'{folder}/words.txt.gz')
        claim['differing'] = {'words': sum(map(len, pages.values())), 'pages': len(pages)}

        # The sick Envoy lets nobody in to read the values, so before the heal it is what Redis said it has stored.
        before, kept = look(case, machine), {**case['kept'](machine), **case['later'](machine)}
        undo = f'{tempfile.mkdtemp()}/undo.json'
        healed = subprocess.run([sys.executable, SPLINTER, 'heal', machine, '--certificate', f'{folder}/certificate.json', '--health', case['check'],
                                 '--undo', undo, '--limit', str(case['limit'])], stdout=subprocess.PIPE, text=True)
        say('the running machine:', healed.stdout.strip())
        time.sleep(1)
        after, kept_after = look(case, machine), case['kept'](machine)
        with open(f'{folder}/heal.json', 'w') as file:
            json.dump({'before': before, 'answer': json.loads(healed.stdout), 'after': after,
                       'kept': {name: {'before': kept[name], 'after': kept_after[name]} for name in kept}}, file, indent=1)

        points = ['--healthy', pair[0], '--sick', pair[1]]
        claim['besides'] = 0 if options.no_more else ask_more(case, points, folder, [word['at'] for word in claim['words']], options.parallel)
        claim['run'] = {'server': os.environ.get('RUN_NAME', ''), 'kernel': os.uname().release, 'virtax': open(os.path.join(TOP, 'virtax', 'COMMIT')).read().strip(),
                        'day': time.strftime('%Y-%m-%d', time.gmtime()), 'seconds': round(time.monotonic() - began)}
        with open(f'{folder}/certificate.json', 'w') as file:
            json.dump(claim, file, indent=1)

        good = subprocess.run([options.recount, folder, 'again', options.case, *pair, f'{folder}/again.json']).returncode == 0
        good &= subprocess.run([options.recount, folder]).returncode == 0
        for name in ('copies.jsonl', 'more.jsonl'):
            if os.path.exists(f'{folder}/{name}'):
                subprocess.run(['gzip', '-9nf', f'{folder}/{name}'], check=True)
        say('all good' if good else 'something does not hold')
        return not good
    finally:
        end(machine)
        for point in pair:
            vx('point', 'remove', point)
        shutil.rmtree('/var/tmp/record-memory', ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
