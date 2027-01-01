"""Tests the search without any machine: made-up memories, a cure, words that kill and words that hide the cure.

usage: python3 search/test_search.py"""
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'mixed')]
from search import address, search, search_proved

CASES = 200
FAR = int(os.environ.get('FAR', 10))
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


def machine(seed, needed=2, hiding=0, pages=900, cure_kills=False, solvable=True):
    """A made-up memory as large as a real one, and what its copies do. Measured on real ones: about 1 page in 12 has a
    word that kills and is no address, half of the harmless words together are survived about every second time.
    `hiding` words anywhere hide the cure. `cure_kills`: all but the last of the cure's words kill without it."""
    chance = random.Random(seed)
    memory = {page * 4096: [page * 4096 + 8 * n for n in range(chance.randint(1, 50))] for page in range(pages)}
    words = [at for page in memory.values() for at in page]
    values = {at: (5, POINTER if chance.random() < 0.5 else 9) for at in words}
    numbers = [at for at in words if values[at][1] == 9]
    bad = {chance.choice(page) for page in memory.values() if chance.random() < 0.08} | {at for at in words if values[at][1] == POINTER and chance.random() < 0.01}
    cure, hides = set(), set()
    while len(cure) < needed:
        at = chance.choice(numbers)
        if at not in bad and at // 4096 not in {one // 4096 for one in cure}:
            cure.add(at)
    while len(hides) < hiding:
        hides |= {chance.choice(numbers)} - cure - bad
    pairs = [set(chance.sample(numbers, 2)) for _ in range(3)]
    saved = [chance.sample(numbers, 3) for _ in range(6)]     # the first two kill together, but not when the third is there
    last = max(cure)
    special = bad | cure | hides | set().union(*pairs, *saved)

    def attempt(group):
        there = special.intersection(group)
        if there & bad or any(pair <= there for pair in pairs) or any({one, two} <= there and not three in there for one, two, three in saved) or cure_kills and there & cure - {last} and last not in there:
            return 'died' if sum(there) % 16 else 'void'
        return 'healthy' if solvable and cure <= there and not hides & there else 'sick'
    return memory, attempt, values.get, sorted(cure)


def one_of(seed, asked, most):
    """Whether one made-up machine is cured with the right words, and how many were tried."""
    memory, attempt, values, cure = machine(seed, **asked)
    tried = []
    found = search(memory, lambda group: tried.append(1) or attempt(group), 4, say=lambda *_: None, values=values, most=most)
    return found == (cure if asked.get('solvable', True) else None), len(tried)


def several(asked, cases, most=4000):
    """How many of the made-up machines are cured with the right words, and the machines tried for each."""
    with ProcessPoolExecutor() as pool:
        seen = list(pool.map(one_of, range(cases), [asked] * cases, [most] * cases))
    return sum(right for right, _ in seen), sorted(tried for _, tried in seen)


def false_cure(seed, fakes, right=True):
    """A machine with `fakes` words that only look like a cure: what comes of it, and how many machines it takes."""
    chance, tried = random.Random(seed), []
    pages = {page * 4096: [page * 4096 + 8 * n for n in range(20)] for page in range(200)}
    cure, *others = chance.sample([at for page in pages.values() for at in page], fakes + 1)

    def attempt(group):
        tried.append(1)
        return 'healthy' if set(others) & set(group) or right and cure in group else 'sick'
    found = search_proved(pages, attempt, lambda words: words == [cure], 4, say=lambda *_: None, values=lambda _: (5, 9), most=2000)
    return found == ([cure], True) if right else not found[1] and found[0] in [[one] for one in others], len(tried)


def main():
    for what, asked in (('a word that holds no address', {}), ('a word that holds an address', {'cure_is_address': True}),
                        ('without the values', {'known': False}), ('two words near it hide the cure', {'hiding': 2})):
        right = sum(found(seed, **asked) for seed in range(CASES))
        check(f'{what}: found {CASES} of {CASES}', right == CASES, right)
    soon = sum(beside(seed) < 170 for seed in range(CASES))      # the cheap rounds have 151 groups
    check('words close by that kill a program: 9 of 10 cures are found in the cheap rounds', soon >= CASES * 0.9, f'{soon} of {CASES}')
    for what, asked, most in (('one word in a large memory', {'needed': 1}, 4000), ('two words far apart', {}, 4000), ('three words far apart', {'needed': 3}, 4000),
                              ('two words, and two others hide the cure', {'hiding': 2}, 4000), ('two words, and one kills without the other', {'cure_kills': True}, 4000),
                              ('no cure', {'solvable': False}, 2000)):
        right, tried = several(asked, FAR, most)
        check(f'{what}: right {FAR} of {FAR}', right == FAR, f'{right}, {tried[len(tried) // 2]} machines at the median, {tried[-1]} at most')
        check('  never more machines than allowed', tried[-1] <= most)
    numbers = (0, 1, 0xffffffffffffffff, 0x271000000000, 0x100000000, 0x0001010100000008)
    check('numbers are no addresses', not any(map(address, numbers)))
    check('addresses are', all(map(address, (0x7fef6209d481, 0x5581c0de1000, 0xc000123000, 0xffff888012345678, 0xffffffff81000000, 0xff4820ec4232c228))))
    check('no cure: none is found', search({0: [0, 8], 4096: [4096]}, lambda _: 'sick', 2, say=lambda *_: None, values=lambda _: (1, 2)) is None)
    tried = []
    many = {page * 4096: [page * 4096 + 8 * n for n in range(512)] for page in range(50)}
    search(many, lambda group: tried.append(group) or 'void', 4, say=lambda *_: None, most=100)
    check('it gives up after the most machines it may try', len(tried) == 100, len(tried))
    for what, fakes, right in (('two words that only look like a cure: the right one is found', 2, True),
                               ('only words that look like a cure: one is given, as not proved', 2, False)):
        seen = [false_cure(seed, fakes, right) for seed in range(40)]
        check(what, all(good for good, _ in seen) and max(tried for _, tried in seen) <= 2000, f'{sum(good for good, _ in seen)} of 40, {max(tried for _, tried in seen)} machines at most')
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
