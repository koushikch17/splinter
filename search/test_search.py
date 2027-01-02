"""Tests the search without any machine: made-up memories, a cure, words that kill and words that hide the cure.

usage: python3 search/test_search.py"""
import os
import random
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'mixed')]
from find import find
from search import address, by_number, search, search_proved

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


class MadeUp:
    """Answers `find` as a runner does, for a machine with words that cure. Each of `ways` is a set of words that cures
    when all of it is healthy. A healthy machine breaks when no way is left whole; a way of no words cures nothing and
    always stays whole. The words in `fakes` cure as well, and break nothing. `slips` gives, for a set of words, how many of the first healthy copies do not break though they should."""
    def __init__(self, seed, ways, fakes=0, slips=None):
        chance = random.Random(seed)
        self.ready, self.lock, self.asked = {'parallel': 4, 'values': True}, threading.Lock(), 0
        self.pages = {page * 4096: [page * 4096 + 8 * n for n in range(chance.randint(1, 40))] for page in range(60)}
        words = chance.sample([at for page in self.pages.values() for at in page], sum(ways) + fakes)
        self.ways = [{words.pop() for _ in range(size)} for size in ways]
        self.fakes, self.real = set(words), set().union(*self.ways)
        self.slips = {frozenset(chosen(self)): times for chosen, times in (slips or {}).items()}

    def ask(self, question):
        return {'values': [{'at': at, 'sick': '5', 'healthy': '9'} for at in question['values']]}

    def trial(self, words, base, part):
        words = set(words)
        with self.lock:
            self.asked += 1
            if base == 'sick':
                return 'healthy' if words & self.fakes or any(way and way <= words for way in self.ways) else 'sick'
            if self.slips.get(frozenset(words), 0):
                self.slips[frozenset(words)] -= 1
                return 'healthy'
            return 'healthy' if any(not way & words for way in self.ways) else 'sick'


def certified(*asked, **more):
    """A made-up machine, the certificate that `find` writes for it, and the words in that."""
    made = MadeUp(*asked, **more)
    paper = find({'case': 'made up', 'pages': [{'at': at, 'words': words} for at, words in made.pages.items()]}, made, say=lambda *_: None)
    return made, paper, {word['at'] for word in paper['words']}


def cures_together():
    """Words that each cure alone, and that only together are all that is wrong."""
    for what, ways, fakes in (('two words that each cure alone', [1, 1], 0), ('two such words beside a false cure', [1, 1], 1),
                              ('two such words beside two false cures', [1, 1], 2), ('three words that each cure alone', [1, 1, 1], 0),
                              ('sixteen words that each cure alone', [1] * 16, 0)):
        seen = [certified(seed, ways, fakes) for seed in range(20 if len(ways) < 16 else 2)]
        found = [(made, paper, words) for made, paper, words in seen if paper['verdict'] == 'found']
        # In a memory this small, one of the random other words of a proof is now and then a cure itself. Then it is refused.
        check(f'{what}: exactly these are found', len(found) >= len(seen) * 0.9 and all(words == made.real for made, _, words in found), f'{len(found)} of {len(seen)}')
        check('  and the certificate says that each cures alone, and none can be missing', bool(found) and all(
            {one['at'] for one in paper.get('alone', [])} == made.real and all(one['cure'] == one['without'] == [8, 8] for one in paper['alone']) for made, paper, _ in found))
    for what, ways, fakes, slips in (('two false cures and nothing else', [0], 2, None), ('seventeen words that each cure alone are too many', [1] * 17, 0, None),
                                     ('two words that cure together, or a third one alone', [2, 1], 0, None),
                                     ('a proof that failed by chance, beside a false cure', [1], 1, {lambda made: made.real: 1}),
                                     ('a proof of two that failed by chance, beside a false cure', [1, 1], 1, {lambda made: made.real: 1})):
        seen = [certified(seed, ways, fakes, slips) for seed in range(10 if len(ways) < 17 else 2)]
        # The right words alone may be found. What is never allowed is a wrong word, or one that is missing.
        wrong = sum(paper['verdict'] == 'found' and words != made.real for made, paper, words in seen)
        check(f'{what}: no wrong words are called proved', wrong == 0, f'{wrong} of {len(seen)}, {sum(paper["verdict"] == "found" for _, paper, _ in seen)} found')
        if what.startswith(('two false', 'seventeen')):
            check('  and it is refused', all(paper['verdict'] == 'refused' for _, paper, _ in seen))
    made, paper, words = certified(1, [1])
    check('one word whose proof holds: nothing is asked besides', words == made.real and 'alone' not in paper and made.asked == paper['trials'] and sum(of for _, of in paper['proof'].values()) == 24)


class Quick(MadeUp):
    """The same, as a runner with --quick: a word in three pages of a hundred makes a copy silent for a while, and what is dropped is not asked."""
    def __init__(self, *asked, **more):
        super().__init__(*asked, **more)
        self.ready.update(quick=True, waiting=8)
        chance = random.Random(5)
        self.kills = {chance.choice(words) for words in self.pages.values() if chance.random() < 0.03} - self.real - self.fakes
        self.numbers, self.dropped, self.drops = 0, 0, 0

    def drop(self):
        self.dropped, self.drops = self.numbers, self.drops + 1

    def trial(self, words, base, part):
        with self.lock:
            self.numbers += 1
            number = self.numbers
        if self.kills & set(words):
            time.sleep(0.01)
            if number <= self.dropped:
                return 'dropped'
            with self.lock:
                self.asked += 1
            return 'void'
        return super().trial(words, base, part)


def search_quickly():
    """The search with `hurry`: the same words, and never others, in cases of every kind."""
    for what, ways, fakes, verdict in (('one word', [1], 0, 'found'), ('two words that cure together', [2], 0, 'found'),
                                       ('two words that each cure alone', [1, 1], 0, 'found'), ('one word beside two false cures', [1], 2, 'found'),
                                       ('two false cures and nothing else', [0], 2, 'refused')):
        made = [Quick(seed, ways, fakes) for seed in range(20)]
        papers = [find({'case': 'made up', 'pages': [{'at': at, 'words': words} for at, words in one.pages.items()]}, one, say=lambda *_: None) for one in made]
        right = sum(paper['verdict'] == verdict and (verdict != 'found' or {word['at'] for word in paper['words']} == one.real) for one, paper in zip(made, papers))
        check(f'quickly, {what}: {verdict} at least 18 of 20', right >= 18, right)
        check('  and no wrong words are called proved', not any(paper['verdict'] == 'found' and {word['at'] for word in paper['words']} != one.real for one, paper in zip(made, papers)))
        check('  and every copy is counted once', all(paper['trials'] == one.asked for one, paper in zip(made, papers)))
    for seed in range(CASES):
        chance = random.Random(seed)
        words, tried = list(range(0, 8 * chance.randint(2, 1500), 8)), []
        cure, bad = chance.choice(words), set(chance.sample(words, 1)) if seed % 2 else set()

        def ask(groups):
            tried.extend(groups)
            return ['healthy' if cure in group else 'void' if bad & set(group) else 'sick' for group in groups]
        by_number(words, ask)
        if [cure] not in tried:
            check('the word is found by its number', False, seed)
            break
    else:
        check(f'the word is found by its number, {CASES} of {CASES}', True)


def near_killers(seed, hurry, flips=False):
    """How many machines find a cure that lies between pages that kill. `flips`: groups of more than 4 pages that hold the cure die."""
    chance, tried = random.Random(seed), []
    pages = {page * 4096: [page * 4096 + 8 * n for n in range(20)] for page in range(1200)}
    cure = chance.randrange(1200)
    kills = {page for page in range(1200) if chance.random() < 0.045} | {cure + step for step in (-3, -1, 1, 3) if seed % 2 and chance.random() < 0.5}
    kills.discard(cure)
    word = cure * 4096 + 8 * chance.randrange(20)

    def attempt(group):
        tried.append(1)
        there = {at // 4096 for at in group}
        return 'void' if kills & there or flips and cure in there and len(there) > 4 else 'healthy' if word in group else 'sick'
    right = search(pages, attempt, 1, say=lambda *_: None, values=lambda _: (5, 9), hurry=hurry) == [word]
    return len(tried) if right else 4000


def killers_near(times=40):
    """The old order against the one with `hurry`, on the same made-up pairs: groups that killed something are split before harmless ones are asked again."""
    old, quick = ([near_killers(seed, hurry) for seed in range(times)] for hurry in (None, lambda: None))
    more = [new - was for was, new in zip(old, quick)]
    check('a cure between pages that kill: always found, both ways', max(old + quick) < 4000, f'at most {max(old)} machines as it always was and {max(quick)} quickly')
    check('  quickly takes fewer machines in all, and less than half in the worst case', sum(quick) < sum(old) and max(quick) < max(old) / 2, f'{sum(old)} and {sum(quick)} in all')
    check('  and no pair takes 150 more than it did', max(more) < 150, f'{sum(one > 0 for one in more)} of {times} take more, by {max(more)} at most')
    flipped = [near_killers(seed, lambda: None, flips=True) for seed in range(times)]
    check('  also when every group of 8 pages with the cure dies, it is found', max(flipped) < 4000, f'{sorted(flipped)[times // 2]} machines at the median, {max(flipped)} at most')


def without_standing_still():
    """virtax_runner.py with --quick, on copies that are made up: the same answers, in less time."""
    import virtax_runner as runner

    class Made:
        running, why, there = True, '', []

        def __init__(self, point, name, parts, net=None):
            self.id, self.parts = name, parts
            Made.there.append(name)

        def end(self):
            Made.there.remove(self.id)

    def health(copy, limit):      # a copy with word 8 in it is dead: nobody hears of it before the limit
        time.sleep(limit if any(at == 8 for at, _ in copy.parts) else 0.02)
        return ('void', 'no answer') if any(at == 8 for at, _ in copy.parts) else ('healthy' if any(at == 16 for at, _ in copy.parts) else 'sick', '')
    kept, runner.TidyCopy = runner.TidyCopy, Made
    looks, runner.trouble = runner.trouble, lambda copy, began, seen=None: ''
    silent, runner.SILENT = runner.SILENT, 0.1
    try:
        questions = [{'id': n, 'base': 'sick', 'take': [[8 * (n % 4), 8]]} for n in range(32)]
        options = SimpleNamespace(limit=1, net=None, parallel=2, waiting=8)
        seen, took = {}, {}
        for kind, team in ((runner.Mixer, 2), (runner.QuickMixer, 10)):
            mixer, answers = kind({'healthy': 'h', 'sick': 's'}, {'healthy': bytes(64), 'sick': bytes(64)}, health, options, 'made-up-'), []
            begun = time.monotonic()
            with ThreadPoolExecutor(team) as pool:
                list(pool.map(lambda one: mixer.reply(one, answers.append) if kind is runner.QuickMixer else answers.append(mixer.ask(one)), questions))
            took[kind], seen[kind] = time.monotonic() - begun, sorted((one['id'], one['outcome'], one['why']) for one in answers)
        check('without standing still, every answer is the same', seen[runner.Mixer] == seen[runner.QuickMixer] and len(seen[runner.Mixer]) == 32)
        check('  and they come in less than half the time', took[runner.QuickMixer] < took[runner.Mixer] / 2, f'{took[runner.Mixer]:.1f} s and {took[runner.QuickMixer]:.1f} s')
        check('  and as many copies as asked for run again after that', mixer.places.free == 2)
        # A question that is overtaken again and again holds up the whole search when it has the cure.
        began, other = [], runner.QuickMixer({'healthy': 'h', 'sick': 's'}, {'healthy': bytes(16000), 'sick': bytes(16000)}, lambda copy, limit: ('sick', ''), options, 'made-up-')
        starts, line, one_by_one = Made.__init__, iter(range(2000)), threading.Lock()

        def noted(self, point, name, parts, net=None):
            began.append(parts[0][0] // 8 if parts else 0)
            starts(self, point, name, parts, net)

        def work():
            while True:
                with one_by_one:
                    number = next(line, None)
                if number is None:
                    return
                other.reply({'id': number, 'base': 'sick', 'take': [[8 * number, 8]]}, lambda _: None)
        Made.__init__ = noted
        team = [threading.Thread(target=work) for _ in range(10)]
        for one in team:
            one.start()
        for one in team:
            one.join()
        Made.__init__ = starts
        late = max(place - number for place, number in enumerate(began))
        check('the questions begin in their order', late <= 20, f'the one overtaken most by {late}')
        begun, answers = time.monotonic(), []
        dead = threading.Thread(target=mixer.reply, args=({'id': 50, 'base': 'sick', 'take': [[8, 8]]}, answers.append))
        dead.start()
        time.sleep(0.2)
        mixer.drop(51)
        dead.join()
        mixer.reply({'id': 51, 'base': 'sick', 'take': []}, answers.append)
        mixer.reply({'id': 52, 'base': 'sick', 'take': []}, answers.append)
        check('a copy that nobody needs any more is not waited for, and the next one is not started', time.monotonic() - begun < 0.7
              and [(one['outcome'], one.get('dropped', False)) for one in answers] == [('void', False), ('void', True), ('sick', False)], answers)
        check('  and no copy is left', not Made.there and not mixer.untidy)
    finally:
        runner.TidyCopy, runner.trouble, runner.SILENT = kept, looks, silent


def main():
    cures_together()
    search_quickly()
    killers_near()
    without_standing_still()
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
