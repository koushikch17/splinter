#!/usr/bin/env python3
"""Tests rebuild.py with made-up pages. usage: python3 measure/test_rebuild.py"""
import os
import random
import struct
import sys

from rebuild import rebuilt, sum_of

chance, failures = random.Random(5), []


def check(what, good, seen=''):
    print('ok  ' if good else 'FAIL', what, seen)
    if not good:
        failures.append(what)


def changed(page, places):
    words = list(struct.unpack('<512Q', page))
    for at in places:
        words[at] = chance.getrandbits(64)
    return struct.pack('<512Q', *words)


def many(copies_of, times=300):
    """How often the page came back, was refused, and was wrong."""
    seen = {'back': 0, 'refused': 0, 'wrong': 0}
    for _ in range(times):
        page = os.urandom(4096)
        got, _ = rebuilt(copies_of(page), sum_of(page))
        seen['refused' if got is None else 'back' if got == page else 'wrong'] += 1
    return seen


def places(count):
    return chance.sample(range(512), count)


check('a copy with the same bytes is the page', many(lambda page: [changed(page, places(40)), page]) == {'back': 300, 'refused': 0, 'wrong': 0})
check('two copies, 6 other words changed in each', many(lambda page: (lambda all_: [changed(page, all_[:6]), changed(page, all_[6:])])(places(12)))['back'] == 300)
seen = many(lambda page: [changed(page, [7, *places(2)]) for _ in range(4)])
check('a word that every copy wrote is not brought back, and nothing wrong is given', seen['back'] == seen['wrong'] == 0, seen)
seen = many(lambda page: [changed(page, places(30)) for _ in range(3)])
check('too many doubts are refused', seen['refused'] == 300, seen)
check('one changed copy alone is refused', many(lambda page: [changed(page, [3])])['refused'] == 300)
print(f'{len(failures)} failed' if failures else 'all good')
sys.exit(bool(failures))
