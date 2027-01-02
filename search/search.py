"""A plain search for the words that cure a sick machine. It knows two memories and a health check, nothing else.

The pages that differ are tried a few at a time: a group that changes nothing is out. A group that cures
is split until one word is left. A group that kills a program or the machine may hide a cure behind its
other words, so it is split as well.

Most machines die of old addresses: a list whose next entry is somewhere else by now. So when the values
are known, the first rounds leave addresses out and take more pages at a time. What they do not find is
looked for among all words, as if they had not been.

A group that stays sick may still hold the cure: another of its words can break the program in a way that
looks just as sick. So words are tried several times, each time with other neighbours, taken from far away:
words that break the same program are often close together. Splitting the groups that killed something takes
the most machines, and comes last.

When no single place cures, together.py looks for words far apart that only cure together: for a short time before
each part of the search that takes many machines, and at the end with the machines that are kept for that."""
import random
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from splinter_mix import WORD
from together import DRAWS, MORE, draw_from, larger_and_larger, shrink


TOGETHER = 16     # the most words of several cures that are proved together: each costs up to 48 machines


class Limit(Exception):
    """No more machines may be tried."""


def pieces(words, memory):
    """The words' bytes, neighbours together, as a mix takes them."""
    found = []
    for at in sorted(words):
        if found and found[-1][0] + len(found[-1][1]) == at:
            found[-1] = (found[-1][0], found[-1][1] + memory[at:at + WORD])
        else:
            found.append((at, memory[at:at + WORD]))
    return found


def address(value):
    """Whether a value looks like an address: of a program, of Go's heap, or of the kernel, which
    has more room on newer processors. One with an empty lower half is rather two numbers beside each other."""
    return value & 0xffffffff != 0 and (1 << 44 <= value < 1 << 47 or value >> 32 == 0xc0 or 0xff10000000000000 <= value < 0xfffffffffffff000)


def stages(pages, harmless, values):
    """The words page by page, the most harmless first: those of groups that stayed sick before those that were
    only in groups that killed something, and numbers before addresses."""
    def kind(at):
        healthy, sick = [address(value) for value in values(at)[::-1]] if values else (False, False)
        return (healthy, sick) if at in harmless else (2, healthy or sick)

    names = {(0, 0): 'no address in them', (0, 1): 'and no address put in', (1, 0): 'and new addresses', (1, 1): 'and other addresses',
             (2, 0): 'and numbers that killed a smaller set', (2, 1): 'and addresses that did'}
    found = {}
    for page in pages:
        for at in page:
            found.setdefault(kind(at), {}).setdefault(at // 4096, []).append(at)
    return [(names[which], which[0] < 2, list(found[which].values())) for which in sorted(found)]


def only_together(words, proves, needs_all):
    """What is left of these words when all that their proof holds without is taken out, or None.

    Each word goes out alone, and only when the rest still holds both ways. A false cure goes out like that: the
    others cure without it and break a healthy machine without it. But a proof that failed by chance would keep a false
    cure in, as the two then hold together because of one of them alone. So `needs_all(words)` has the last word."""
    if len(words) > TOGETHER or not proves(words):
        return None
    for word in words:
        rest = [at for at in words if at != word]
        if rest and proves(rest):
            words = rest
    return words if len(words) == 1 or needs_all(words) else None


def search_proved(pages, attempt, proves, at_once, say=print, most=4000, further=1500, needs_all=None, **how):
    """(words, whether their proof holds). `proves(words)` tries them both ways.

    Words can look like a cure and be none: a limit that is switched off lets everybody in. Their proof does not hold
    then, because the sick value does not break a healthy machine. So these words are left out and the search goes
    on, with at most `further` machines. When nothing better is found, the first words are given, as not proved.

    Two words can also be wrong at once, where each healthy one alone is enough to cure. Then neither breaks a healthy
    machine alone, and both are left out. So what was left out is proved together as well, when `needs_all` is given:
    it says of several words whether each cures alone every time, and whether a healthy machine stays healthy
    every time when any one of them is missing."""
    tried, failed = [], []

    def counted(words):
        tried.append(1)
        return attempt(words)

    first = found = search(pages, counted, at_once, say=say, most=most, **how)
    left = min(further, most - len(tried))
    while found and not proves(found):
        failed += found
        if needs_all and len(failed) > len(found) and (joint := only_together(sorted(failed), proves, needs_all)):
            say(f'{len(failed)} words whose proofs did not hold one by one were proved together: {len(joint)} are needed')
            return joint, True
        pages = {page: kept for page, words in pages.items() if (kept := [at for at in words if at not in found])}
        if left <= 0:
            return first, False
        say(f'the proof of {len(found)} {"word" if len(found) == 1 else "words"} does not hold: left out, and the search goes on')
        tried.clear()
        found = search(pages, counted, at_once, say=say, most=left, **how)
        left -= len(tried)
    return (found, True) if found else (first, False)


class Line:
    """Groups that wait for their turn. Of one that killed something, the halves come behind the others, page by page down
    to one page. The second half waits for the first: when that is harmless, the second is what kills, and is split unasked."""
    def __init__(self, groups):
        self.groups, self.second = deque(groups), {}

    def __iter__(self):
        return self

    def __next__(self):
        if not self.groups:
            raise StopIteration
        return self.groups.popleft()

    def told(self, group, outcome):
        other = self.second.pop(group[0], None)
        if other and outcome == 'sick':
            self.split(other)
        elif other:
            self.groups.append(other)
        if outcome in ('void', 'died'):
            self.split(group)

    def split(self, group):
        pages = {}
        for at in group:
            pages.setdefault(at // 4096, []).append(at)
        pages = list(pages.values())
        middle = len(pages) // 2
        if middle:
            first, second = sum(pages[:middle], []), sum(pages[middle:], [])
            self.second[first[0]] = second
            self.groups.append(first)


def by_number(words, ask):
    """Looks for the one word of a cure in one round, and not in a round for each half. Copy n takes the words whose
    number has bit n set. When one word cures, the copies that are healthy spell its number. A copy that died says
    nothing of its bit, so both are tried. The word is then tried alone: `ask` keeps it when it cures. When it does not,
    nothing is concluded, and the halves are tried as ever."""
    bits = (len(words) - 1).bit_length()
    outcomes = ask([[at for number, at in enumerate(words) if number >> bit & 1] for bit in range(bits)])
    numbers, unclear = [sum(1 << bit for bit, outcome in enumerate(outcomes) if outcome == 'healthy')], 0
    for bit, outcome in enumerate(outcomes):
        if outcome in ('void', 'died') and unclear < 3:
            unclear += 1
            numbers += [number | 1 << bit for number in numbers]
    ask([[words[number]] for number in numbers if number < len(words)])


def search(pages, attempt, at_once, together=4, say=print, values=None, first=8, most=4000, hurry=None):
    """The words that cure, or None. `pages` is {address: words}. `attempt(words)` gives healthy, sick, void, or
    died: void, but the machine still answers and only a program is gone. Those are split first, because
    what is wrong in a program is in the memory that the program uses. `values(word)` gives its sick and its
    healthy value; `first` is how many pages the first rounds take together.
    After `most` machines it gives up. The last third of them is kept for words that lie far apart.

    With `hurry` the same groups are tried in the same order, without a stop between the first steps and without
    waiting for the rest once a group cures. `hurry()` is called then: what was asked before needs no answer any more.
    The word in that group is looked for with `by_number` first."""
    seen, harmless, until = Counter(), set(), most - most // 3

    def try_all(groups, told=lambda group, outcome: None):
        """Tries the groups, and stops at the first that cures. Gives it, and those to split. `told` hears every outcome."""
        cured, split, waiting, left = None, {'died': [], 'void': []}, {}, iter(groups)
        while True:
            while not cured and seen.total() + len(waiting) < until and len(waiting) < at_once and (group := next(left, None)):
                waiting[pool.submit(attempt, group)] = group
            if not waiting:
                return cured, split
            for done in wait(waiting, return_when=FIRST_COMPLETED).done:
                group, outcome = waiting.pop(done), done.result()
                seen[outcome] += 1
                if outcome == 'healthy':
                    cured = cured or group
                elif outcome == 'sick':
                    harmless.update(group)
                elif outcome in split and len(group) > 1:
                    split[outcome].append(group)
                told(group, outcome)
            if cured and hurry:
                seen['not needed'] += len(waiting)
                hurry()
                return cured, split

    pool = ThreadPoolExecutor(at_once)
    try:
        order = list(pages.values())
        def in_groups(pages, size, shift=0):
            starts = [0, *range(shift or size, len(pages), size)]
            return [sum(pages[at:end], []) for at, end in zip(starts, [*starts[1:], len(pages)])]

        def without(addresses):
            return [words for words in ([at for at in page if not addresses(*values(at))] for page in order) if words]

        def mixed(pages, seed):
            return random.Random(seed).sample(pages, len(pages))

        def ask(groups):
            """The outcome of every group. The smallest that cured is kept."""
            nonlocal cured
            outcomes = list(pool.map(attempt, groups[:until - seen.total()]))
            seen.update(outcomes)
            harmless.update(*(group for group, outcome in zip(groups, outcomes) if outcome == 'sick'))
            cured = min([group for group, outcome in zip(groups, outcomes) if outcome == 'healthy'] + [cured or []], key=lambda group: len(group) or 1 << 62)
            if len(outcomes) < len(groups):
                raise Limit
            return outcomes

        def far_apart(look, *asked):
            try:
                look(*asked, ask, at_once, say)
            except Limit:
                say('no more machines may be used for this')
            say(f'{"a cure of" if cured else "no cure of"} words far apart: {dict(seen)} so far')

        cheap, fewer, single, cured = [], [], [], None
        if values:
            neither, new = without(lambda sick, healthy: address(sick) or address(healthy)), without(lambda sick, healthy: address(healthy))
            cheap = [('no address in them', in_groups(neither, first)), ('no address put in', in_groups(new, first, first // 2)),
                     ('no address in them, other neighbours', in_groups(mixed(neither, 1), first))]
            fewer = [('no address in them, fewer and other neighbours', in_groups(mixed(neither, 2), first // 2))]
            single = [('no address put in, one page at a time', in_groups(new, 1))]
        if hurry and cheap:
            # What kills does so beside any neighbour, and hides the cure. So the groups that killed something are split at once,
            # down to single pages, before any group that stayed sick is asked again.
            line = Line(cheap[0][1])
            cured, _ = try_all(line, line.told)
            say(f'{len(cheap[0][1])} groups, {cheap[0][0]}, and the halves of those that killed something: {dict(seen)}')
            cheap = cheap[1:]
        if hurry and cheap and not cured:
            cheap = [('; '.join(name for name, _ in cheap), sum((groups for _, groups in cheap), []))]
        split = {'died': [], 'void': []}
        for name, groups in [] if cured else [*cheap, ('all words', in_groups(order, together)), *fewer]:
            cured, more = try_all(groups)
            if name == 'all words':
                split = more
            say(f'{len(groups)} groups, {name}: {dict(seen)}')
            if cured:
                break
        if not cured and harmless:
            far_apart(draw_from, stages(order, harmless, values)[0][2], DRAWS)
        while not cured and (split['died'] or split['void'] or single) and seen.total() < until:
            if not split['died'] and single:
                name, groups = single.pop()
                # A page that kills alone always does, but other words beside it can prevent that. So only what it does
                # alone counts from here on: one such page among many harmless ones kills most large sets.
                harmless.difference_update(*groups)
                cured, _ = try_all(groups)
                say(f'{len(groups)} groups, {name}: {dict(seen)}')
                if not cured:
                    # By now it is known of nearly every page whether it kills. What is left takes the most machines.
                    until = min(until, seen.total() + most // 10)
                    if harmless:
                        far_apart(draw_from, stages(order, harmless, values)[0][2], MORE)
                if not cured:
                    far_apart(larger_and_larger, stages(order, harmless, values)[:1])
                    until = most - most // 3
                continue
            kind = 'died' if split['died'] else 'void'
            halves = [half for group in split.pop(kind) for half in (group[:len(group) // 2], group[len(group) // 2:])]
            split[kind] = []
            cured, more = try_all(halves)
            for outcome, groups in more.items():
                split[outcome] += groups
            say(f'{len(halves)} parts of those that {"killed a program" if kind == "died" else "killed the machine"}: {dict(seen)} so far')
        until = most
        if not cured:
            far_apart(larger_and_larger, stages(order, harmless, values))
        if hurry and cured and len(cured) > 2:
            try:
                by_number(cured, ask)
            except Limit:
                pass
            say('the word is found by its number' if len(cured) == 1 else 'no word is found by its number: the halves are tried')
        # A half that cures is split again. When neither does alone, the words that are needed are in both.
        while cured and len(cured) > 1:
            middle = len(cured) // 2
            smaller, _ = try_all([cured[:middle], cured[middle:]])
            if not smaller:
                far_apart(shrink, cured)
                break
            cured = smaller
    finally:
        pool.shutdown(wait=not hurry)
    cured = sorted(cured) if cured else None
    say(f'{seen.total()} machines tried in all: {dict(seen)}{", and it gives up" if not cured and seen.total() >= most else ""}')
    return cured
