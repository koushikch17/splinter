#!/usr/bin/env python3
"""Tests the names of words on a real virtax, with Redis in a machine.

usage: sudo -E env PATH=$PATH python3 mixed/test_names.py     (after: . ~/splinter.env)

Redis itself says where it keeps a value (DEBUG OBJECT), so the address in a name can be compared with that.
Its settings are in a static variable called `server`."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'faults')]
from fault_machine import inside, make, pair
from names import fill
from splinter_mix import WORD, Failed, differing, end, memory_of, vx

MARK = b'Zq7splinterMARK!'      # sixteen bytes that are nowhere else
failures = []


def check(what, good, seen=''):
    print('ok  ' if good else 'FAIL', what, seen, flush=True)
    if not good:
        failures.append(what)


def number(memory, at):
    return f'{int.from_bytes(memory[at:at + WORD], "little"):016x}'


def named(point, memory, places):
    """The names of these words, filled in as `splinter find` does."""
    certificate = {'words': [{'at': at, 'sick': number(memory, at), 'name': ''} for at in places], 'notes': []}
    fill(certificate, point, 'names-copy')
    print('    ', certificate['notes'] or 'no notes')
    return {word['at']: word['name'] for word in certificate['words']}


def run(healthy, sick, told):
    h, s = memory_of(healthy, 'names-memory'), memory_of(sick, 'names-memory')

    # 1. A value on the heap, whose address Redis told.
    marks, at = [], s.find(MARK)
    while at >= 0:
        marks.append((at + WORD - 1) // WORD * WORD)
        at = s.find(MARK, at + 1)
    given = named(sick, s, marks)
    for at in marks:
        print(f'     {at:#x}: {given[at] or "no name"}')
    near = [name for name in given.values() if (seen := re.search(r'redis-server \(pid \d+\).* at (0x[0-9a-f]+)$', name)) and 0 <= int(seen[1], 16) - told < 64]
    check('a stored value is named as Redis\'s own, at the address Redis tells', len(near) == 1, f'{told:#x}')

    # 2. The setting that the fault changed: from 10000 clients to 1.
    settings = [at for page in differing(h, s).values() for at in page
                if any(h[at + n:at + n + 4] == (10000).to_bytes(4, 'little') and s[at + n:at + n + 4] == (1).to_bytes(4, 'little') for n in (0, 4))]
    given = named(sick, s, settings)
    check('the changed setting is in the variable `server`', any(re.fullmatch(r'redis-server \(pid \d+\): server\+0x[0-9a-f]+', name) for name in given.values()), given)

    # 3. A word that does not hold what the certificate says gets no name.
    certificate = {'words': [{'at': settings[0], 'sick': '0123456789abcdef', 'name': ''}], 'notes': []}
    fill(certificate, sick, 'names-copy')
    check('a word with another value gets no name', certificate['words'][0]['name'] == '' and not certificate['notes'], certificate['notes'])


def main():
    machine, points = make('names'), []
    try:
        inside(machine, f'/srv/tool order SET mark {MARK.decode()}')
        told = re.search(r'at:(0x[0-9a-f]+)', inside(machine, '/srv/tool order DEBUG OBJECT mark') or '')
        if not told:
            raise Failed('Redis does not tell where its value is')
        points += pair(machine, 'too-few-clients', 'names')
        run(*points, int(told[1], 16))
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_names: {failed}')
