#!/usr/bin/env python3
"""Makes what the page shows from the raw records, so that no number on it is typed by hand.

usage: python3 judge/page/build.py [RECOUNT.wasm]      needs no server; without the argument the checker stays as it is

Writes made/data.js, and for each case made/record-CASE.js: the raw record itself, which the page hands to the checker."""
import base64
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGE = os.path.join(HERE, '..')
sys.path.insert(0, os.path.join(JUDGE, '..', 'search'))
sys.path.insert(0, os.path.join(JUDGE, '..', 'mixed'))
from search import address

CASES = ('envoy', 'speaker')
TILE = 8
SHORT = {'healthy': 'h', 'sick': 's', 'void': 'v'}


def text(path):
    with (gzip.open(path, 'rt') if path.endswith('.gz') else open(path, encoding='utf-8')) as file:
        return file.read()


def copies(folder, name):
    return [json.loads(line) for line in text(f'{folder}/{name}.gz').splitlines()]


def put_in(one):
    return frozenset(at for start, length in one['take'] for at in range(start, start + length, 8))


def case(name):
    folder = os.path.join(JUDGE, 'records', name)
    pages = {}
    for line in text(f'{folder}/words.txt.gz').splitlines():
        part = line.split()
        if part[0] == 'page':
            page = int(part[1], 16)
            pages[page] = []
        else:
            pages[page].append((page + int(part[0], 16), part[1], part[2]))
    plain = {page: [one for one in words if not address(int(one[1], 16)) and not address(int(one[2], 16))] for page, words in pages.items()}
    order = [page for page in plain if plain[page]]
    claim = json.loads(text(f'{folder}/certificate.json'))
    word = claim['words'][0]
    home = word['at'] // 4096 * 4096

    # The answers that were recorded for somebody who searches by hand.
    answers = {}
    for one in copies(folder, 'more.jsonl'):
        if one['part'] == 'control':
            continue
        kind, size, first = one['part'].split()
        answers[f'{one["base"][0]}{kind[0]}{size}.{first}'] = [SHORT[one['outcome']], one['ms']]

    # Which blocks the search itself asked for, in its order. Its first round takes the same blocks.
    blocks = {frozenset(at for page in order[n:n + TILE] for at, _, _ in plain[page]): n // TILE for n in range(0, len(order), TILE)}
    asked = [one for one in copies(folder, 'copies.jsonl') if one['part'] != 'control']
    search = [[blocks.get(put_in(one), -1), SHORT[one['outcome']], len(put_in(one))] for one in asked if one['part'] == 'search']
    proof = {part: [SHORT[one['outcome']] for one in asked if one['part'] == part] for part in ('cure', 'reverse', 'random')}
    return {
        'run': claim['run'], 'verdict': claim['verdict'], 'memory_pages': 512 * 256, 'pages': len(pages), 'words': sum(map(len, pages.values())),
        'order': [[page // 4096, len(plain[page]), len(pages[page])] for page in order],
        'home': order.index(home) if home in order else -1, 'at': word['at'], 'sick': word['sick'], 'healthy': word['healthy'], 'name': word['name'],
        'home_words': [[at, sick, healthy] for at, sick, healthy in plain[home]],
        'answers': answers, 'search': search, 'proof': proof, 'trials': claim['trials'], 'besides': claim['besides'],
        'heal': json.loads(text(f'{folder}/heal.json')), 'again': json.loads(text(f'{folder}/again.json'))}


def state(seen):
    return {name: seen.get(name) for name in ('memory', 'seen_inside', 'phase', 'health', 'old_connection', 'later_values', 'same_programs', 'same_start')} | {
        'mixed': (seen.get('watcher') or {}).get('mixed')}


def cuts():
    folder, found = os.path.join(JUDGE, 'cut', 'results'), {'order': {}, 'chain': {}, 'broken': json.loads(text(os.path.join(JUDGE, 'cut', 'results', 'broken.json')))['cases']}
    for name in sorted(os.listdir(folder)):
        kind, _, victim = name.removesuffix('.json').partition('-')
        if kind not in ('order', 'chain'):
            continue
        given = json.loads(text(f'{folder}/{name}'))
        found[kind][victim] = [{
            'step': one['step'], 'reached': one['reached'], 'held': one.get('held'), 'old': one.get('old_at_the_cut'), 'new': one.get('new_at_the_cut'),
            'after': state(one['after']), 'end': state(one['in_the_end']) if 'in_the_end' in one else None, 'asks': one.get('again', {}).get('asks'),
            'never': one.get('again', {}).get('never', False), 'left': one.get('left_in_the_end')} if one['reached'] else {'step': one['step'], 'reached': False, 'why': one.get('why')}
            for one in given['cases'] if one.get('call') != 0]
    return found


def main():
    made = os.path.join(HERE, 'made')
    os.makedirs(made, exist_ok=True)

    def write(name, what):
        with open(os.path.join(made, name), 'w', encoding='utf-8', newline='\n') as file:
            file.write('// Made by judge/page/build.py from the records. Do not change it by hand.\n' + what + '\n')
    write('data.js', 'const DATA = ' + json.dumps({'cases': {name: case(name) for name in CASES}, 'cuts': cuts()}, separators=(',', ':')) + ';')
    for name in CASES:
        folder, files = os.path.join(JUDGE, 'records', name), {}
        for one in ('words.txt', 'copies.jsonl', 'more.jsonl', 'certificate.json', 'heal.json'):
            packed = f'{folder}/{one}.gz'
            if os.path.exists(packed):
                with open(packed, 'rb') as file:
                    files[one] = {'gz': base64.b64encode(file.read()).decode()}
            else:
                files[one] = {'text': text(f'{folder}/{one}')}
        write(f'record-{name}.js', f'RECORDS[{json.dumps(name)}] = {json.dumps(files)};')
    if len(sys.argv) > 1:
        with open(sys.argv[1], 'rb') as file:
            write('recount.js', f'const RECOUNT = "{base64.b64encode(file.read()).decode()}";')


if __name__ == '__main__':
    main()
