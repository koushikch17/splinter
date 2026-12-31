"""A plain search for the words that cure a sick machine. It knows two memories and a health check, nothing else.

The pages that differ are tried a few at a time: a group that changes nothing is out. A group that cures
is split until one word is left. A group that kills a program or the machine may hide a cure behind its
other words, so it is split as well."""
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from splinter_mix import PAGE, WORD


def pieces(words, memory):
    """The words' bytes, neighbours together, as a mix takes them."""
    found = []
    for at in sorted(words):
        if found and found[-1][0] + len(found[-1][1]) == at:
            found[-1] = (found[-1][0], found[-1][1] + memory[at:at + WORD])
        else:
            found.append((at, memory[at:at + WORD]))
    return found


def search(pages, attempt, at_once, together=4, say=print):
    """The words that cure, or None. `pages` is {address: words}. `attempt(words)` gives healthy, sick, void, or
    died: void, but the machine still answers and only a program is gone. Those are split first, because
    what is wrong in a program is in the memory that the program uses."""
    seen = Counter()

    def try_all(groups):
        """Tries the groups, and stops at the first that cures. Gives it, and those to split."""
        cured, split, waiting, left = None, {'died': [], 'void': []}, {}, iter(groups)
        while True:
            while not cured and len(waiting) < at_once and (group := next(left, None)):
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
        cured, split = try_all([sum(order[n:n + together], []) for n in range(0, len(order), together)])
        say(f'{len(order)} pages, {together} together: {dict(seen)}')
        while not cured and (split['died'] or split['void']):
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
    say(f'{sum(seen.values())} machines tried in all: {dict(seen)}')
    return cured
