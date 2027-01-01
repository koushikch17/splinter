"""Looks for words that lie far apart and only cure together. `search` asks for it when no single place cures.

It builds one large set of healthy words that the sick machine survives, and leaves out what kills it. When such
a set cures, all the words that are needed are in it. Then it is made smaller for as long as it still cures."""
import random

HALVES = 32     # how many halves of a large set that stays sick are tried: one of its words may hide the cure


class Cured(Exception):
    """A set cured. Its words are all we want to know."""


def edge(items, changed, at_once):
    """The number n for which items[:n] is not changed and items[:n + 1] is. No items are not, and all of them
    are. `changed(numbers)` says for which of these numbers of items it is so."""
    low, high = 0, len(items)
    while high - low > 1:
        cuts = sorted({low + (high - low) * n // (at_once + 1) for n in range(1, at_once + 1)} - {low})
        seen = [*changed(cuts), True]
        first = seen.index(True)
        low, high = [low, *cuts][first], [*cuts, high][first]
    return low


def shrink(words, ask, at_once):
    """The fewest of these words that still cure. Each round finds the last word that is needed beside those found
    so far. A set that does not cure, whether sick, void or died, only says that a needed word is missing."""
    words, needed = sorted(words), []

    def cures(groups):
        return [outcome == 'healthy' for outcome in ask(groups)]

    while words and not (needed and cures([needed])[0]):
        n = edge(words, lambda cuts: cures([needed + words[:cut] for cut in cuts]), at_once)
        needed, words = needed + [words[n]], words[:n]
    while len(needed) > 1:
        fewer = [needed[:n] + needed[n + 1:] for n in range(len(needed))]
        good = next((one for one, yes in zip(fewer, cures(fewer)) if yes), None)
        if not good:
            break
        needed = good
    return sorted(needed)


def grow(living, parts, ask, at_once):
    """`living` with every part that it survives, and the parts that it does not."""
    killers = []

    def killed(groups):
        return [outcome != 'sick' for outcome in ask(groups)]

    while parts and killed([sum(parts, living)])[0]:
        n = edge(parts, lambda cuts: killed([sum(parts[:cut], living) for cut in cuts]), at_once)
        killers.append(parts[n])
        living, parts = sum(parts[:n], living), parts[n + 1:]
    return sum(parts, living), killers


def together(stages, ask, at_once, say):
    """Words that cure together, or None. `stages` is [(name, [words of a page, ...])], the most harmless first.
    `ask(groups)` gives the outcome of each."""
    def hunt(groups):
        outcomes = ask(groups)
        if 'healthy' in outcomes:
            raise Cured(groups[outcomes.index('healthy')])
        return outcomes

    living, killers = [], []
    try:
        for name, pages in stages:
            living, more = grow(living, pages, hunt, at_once)
            # What killed a small set may be harmless in a larger one, which has the words that belong to it.
            # So it is tried again, in halves.
            halves = [half for part in killers + more for half in (part[:len(part) // 2], part[len(part) // 2:]) if half]
            living, killers = grow(living, halves, hunt, at_once)
            say(f'one set of {len(living)} words, {name}, is survived but stays sick; {sum(map(len, killers))} words kill it')
            for n in range(0, HALVES, at_once):
                hunt([half_of(living, seed) for seed in range(n, min(n + at_once, HALVES))])
    except Cured as cured:
        words = cured.args[0]
        say(f'a set of {len(words)} words cures: now it is made smaller')
        return shrink(words, ask, at_once)
    return None


def half_of(words, seed):
    """Half of the words, chosen page by page, or word by word for every other seed."""
    chance, size = random.Random(seed), 8 if seed % 2 else 4096
    chosen = {place: chance.random() < 0.5 for place in sorted({at // size for at in words})}
    return [at for at in words if chosen[at // size]]
