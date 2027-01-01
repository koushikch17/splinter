"""Tests the search without any machine: made-up memories, a cure, words that kill and words that hide the cure.

usage: python3 search/test_search.py"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'mixed')]
from search import address, search

CASES = 200
POINTER = 0x7f0000001000
failures = []


def check(what, good, seen=''):
    print('ok  ' if good else 'FAIL', what, seen)
    if not good:
        failures.append(what)


def found(seed, hiding=0, cure_is_address=False, known=True):
    """Whether the search finds the one word that cures. `hiding` words near it make its group look sick."""
    chance = random.Random(seed)
    pages = {page * 4096: [page * 4096 + 8 * n for n in range(chance.randint(1, 40))] for page in range(60)}
    words = [at for page in pages.values() for at in page]
    values = {at: (5, POINTER if chance.random() < 0.3 else 9) for at in words}
    cure = chance.choice([at for at in words if (values[at][1] == POINTER) == cure_is_address])
    kills = {at for at in words if at != cure and chance.random() < (0.4 if values[at][1] == POINTER else 0.002)}
    near = [at for at in words if at // 4096 != cure // 4096 and abs(at - cure) < 4 * 4096]
    hides = set(chance.sample(near, min(hiding, len(near))))
    kind = {at: 'died' if at % 16 else 'void' for at in kills}

    def attempt(group):
        killed = next((kind[at] for at in group if at in kind), None)
        return killed or ('healthy' if cure in group and not hides & set(group) else 'sick')
    return search(pages, attempt, 4, say=lambda *_: None, values=values.get if known else None) == [cure]


def beside(seed):
    """How many machines it takes when words in the pages before and behind the cure kill a program."""
    chance, tried = random.Random(seed), []
    pages = {page * 4096: [page * 4096 + 8 * n for n in range(20)] for page in range(400)}
    cure = chance.randrange(1, 399) * 4096
    kills = {cure - 4096, cure + 4096}

    def attempt(group):
        tried.append(group)
        return 'died' if kills & set(group) else 'healthy' if cure in group else 'sick'
    right = search(pages, attempt, 4, say=lambda *_: None, values=lambda _: (5, 9)) == [cure]
    return len(tried) if right else 4000


def main():
    for what, asked in (('a word that holds no address', {}), ('a word that holds an address', {'cure_is_address': True}),
                        ('without the values', {'known': False}), ('two words near it hide the cure', {'hiding': 2})):
        right = sum(found(seed, **asked) for seed in range(CASES))
        check(f'{what}: found {CASES} of {CASES}', right == CASES, right)
    soon = sum(beside(seed) < 170 for seed in range(CASES))      # the cheap rounds have 151 groups
    check('words close by that kill a program: 9 of 10 cures are found in the cheap rounds', soon >= CASES * 0.9, f'{soon} of {CASES}')
    numbers = (0, 1, 0xffffffffffffffff, 0x271000000000, 0x100000000, 0x0001010100000008)
    check('numbers are no addresses', not any(map(address, numbers)))
    check('addresses are', all(map(address, (0x7fef6209d481, 0x5581c0de1000, 0xc000123000, 0xffff888012345678, 0xffffffff81000000))))
    check('no cure: none is found', search({0: [0, 8], 4096: [4096]}, lambda _: 'sick', 2, say=lambda *_: None, values=lambda _: (1, 2)) is None)
    tried = []
    many = {page * 4096: [page * 4096 + 8 * n for n in range(512)] for page in range(50)}
    search(many, lambda group: tried.append(group) or 'void', 4, say=lambda *_: None, most=100)
    check('it gives up after the most machines it may try', len(tried) == 100, len(tried))
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
