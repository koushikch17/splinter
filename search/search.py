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
the most machines, and comes last."""
import random
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from splinter_mix import WORD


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
    """Whether a value looks like an address: of a program, of Go's heap, or of the kernel. One with an empty lower
    half is rather two numbers beside each other."""
    return value & 0xffffffff != 0 and (1 << 44 <= value < 1 << 47 or value >> 32 == 0xc0 or 0xffff800000000000 <= value < 0xfffffffffffff000)


def search(pages, attempt, at_once, together=4, say=print, values=None, first=8, most=4000):
    """The words that cure, or None. `pages` is {address: words}. `attempt(words)` gives healthy, sick, void, or
    died: void, but the machine still answers and only a program is gone. Those are split first, because
    what is wrong in a program is in the memory that the program uses. `values(word)` gives its sick and its
    healthy value; `first` is how many pages the first rounds take together.
    After `most` machines it gives up."""
    seen = Counter()

    def try_all(groups):
        """Tries the groups, and stops at the first that cures. Gives it, and those to split."""
        cured, split, waiting, left = None, {'died': [], 'void': []}, {}, iter(groups)
        while True:
            while not cured and seen.total() + len(waiting) < most and len(waiting) < at_once and (group := next(left, None)):
                waiting[pool.submit(attempt, group)] = group
            if not waiting:
                return cured, split
            for done in wait(waiting, return_when=FIRST_COMPLETED).done:
                group, outcome = waiting.pop(done), done.result()
                seen[outcome] += 1
                if outcome == 'healthy':
                    cured = cured or group
                elif outcome in split and len(group) > 1:
                    split[outcome].append(group)

    with ThreadPoolExecutor(at_once) as pool:
        order = list(pages.values())
        def in_groups(pages, size, shift=0):
            starts = [0, *range(shift or size, len(pages), size)]
            return [sum(pages[at:end], []) for at, end in zip(starts, [*starts[1:], len(pages)])]

        def without(addresses):
            return [words for words in ([at for at in page if not addresses(*values(at))] for page in order) if words]

        def mixed(pages, seed):
            return random.Random(seed).sample(pages, len(pages))

        cheap, fewer, single = [], [], []
        if values:
            neither, new = without(lambda sick, healthy: address(sick) or address(healthy)), without(lambda sick, healthy: address(healthy))
            cheap = [('no address in them', in_groups(neither, first)), ('no address put in', in_groups(new, first, first // 2)),
                     ('no address in them, other neighbours', in_groups(mixed(neither, 1), first))]
            loose = mixed([[at] for page in neither for at in page], 2)
            fewer = [('no address in them, each word by itself in another order', in_groups(loose, len(loose) * first // 2 // max(1, len(neither)) + 1))]
            single = [('no address put in, one page at a time', in_groups(new, 1))]
        split = {'died': [], 'void': []}
        for name, groups in [*cheap, ('all words', in_groups(order, together)), *fewer]:
            cured, more = try_all(groups)
            if name == 'all words':
                split = more
            say(f'{len(groups)} groups, {name}: {dict(seen)}')
            if cured:
                break
        while not cured and (split['died'] or split['void'] or single) and seen.total() < most:
            if not split['died'] and single:
                name, groups = single.pop()
                cured, _ = try_all(groups)
                say(f'{len(groups)} groups, {name}: {dict(seen)}')
                continue
            kind = 'died' if split['died'] else 'void'
            halves = [half for group in split.pop(kind) for half in (group[:len(group) // 2], group[len(group) // 2:])]
            split[kind] = []
            cured, more = try_all(halves)
            for outcome, groups in more.items():
                split[outcome] += groups
            say(f'{len(halves)} parts of those that {"killed a program" if kind == "died" else "killed the machine"}: {dict(seen)} so far')
        # A half that cures is split again. When neither does alone, single words are taken out instead.
        while cured and len(cured) > 1:
            middle = len(cured) // 2
            smaller, _ = try_all([cured[:middle], cured[middle:]])
            if not smaller:
                smaller, _ = try_all([cured[:n] + cured[n + 1:] for n in range(len(cured))])
            if not smaller:
                break
            cured = smaller
    say(f'{seen.total()} machines tried in all: {dict(seen)}{", and it gives up" if not cured and seen.total() >= most else ""}')
    return cured
