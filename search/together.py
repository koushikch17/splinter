"""Looks for words that lie far apart and only cure together. `search` asks for it when no single place cures.

It builds one large set of healthy words that the sick machine survives, and leaves out what kills it. When such
a set cures, all the words that are needed are in it. Then it is made smaller for as long as it still cures."""
import random
from itertools import chain

DRAWS = 32     # how many large sets are drawn from the words that were harmless in small groups
MORE = 96      # and how many when it is known of every page alone whether it kills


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


def shrink(words, ask, at_once, say=print):
    """The fewest of these words that still cure, by leaving out parts (delta debugging, after Zeller). Each part is
    left out alone, and then all at once that were not needed. Whatever does not cure, whether sick, void or died,
    only says that the part stays: some words kill when others that belong to them are left out."""
    words, parts = sorted(words), 8

    def without(chunks):
        gone = set(chain(*chunks))
        return [at for at in words if at not in gone]

    while len(words) > 1:
        parts = min(parts, len(words))
        chunks = [words[len(words) * n // parts:len(words) * (n + 1) // parts] for n in range(parts)]
        spare = [chunk for chunk, outcome in zip(chunks, ask([without([chunk]) for chunk in chunks])) if outcome == 'healthy']
        if not spare:
            if parts == len(words):
                break
            parts *= 2
            continue
        # All of them, or a half, or a quarter of them; one alone is known to do.
        fewer = [spare[start::step] for step in (1, 2, 4) for start in range(step) if len(spare) > step and start < len(spare)]
        good = [chosen for chosen, outcome in zip(fewer, ask([without(chosen) for chosen in fewer])) if outcome == 'healthy' and len(chosen) < parts]
        words = without(max(good, key=len, default=spare[:1]))
        parts = max(parts * 2 // 3, 8)
    return words


def grow(living, parts, ask, at_once):
    """`living`, a list of parts, with every further part that it survives; and the parts that it does not. A large
    set may die only now and then, so it is asked twice, and the part added last goes when what there is dies."""
    killers = []

    def killed(groups):
        return [outcome != 'sick' for outcome in ask([[*chain(*group)] for group in groups])]

    while parts:
        alone, again, more, once_more = killed([living, living, living + parts, living + parts])
        if alone and again and living:
            killers.append(living[-1])
            living = living[:-1]
        elif not more and not once_more:
            return living + parts, killers
        else:
            n = edge(parts, lambda cuts: killed([living + parts[:cut] for cut in cuts]), at_once)
            killers.append(parts[n])
            living, parts = living + parts[:n], parts[n + 1:]
    return living, killers


def some_of(words, share, seed):
    """A share of the words, chosen page by page, or word by word for every other seed."""
    chance, size = random.Random(seed), 8 if seed % 2 else 4096
    chosen = {place: chance.random() < share for place in sorted({at // size for at in words})}
    return [at for at in words if chosen[at // size]]


def draw(words, ask, at_once, times, first=0):
    """Tries the words together, and then a large share of them, other words each time: another word may hide the
    cure or kill the machine. When most sets die, they get smaller."""
    large, seed = 1, 0
    while words and seed < times:
        groups = [some_of(words, large * (0.5 + 0.1 * (n % 4)), first + seed + n) for n in range(2 * at_once)]
        seen = ask(groups if seed else [words, *groups[1:]])
        dead = sum(outcome != 'sick' for outcome in seen)
        large = max(large * 0.7, 0.1) if dead * 2 > len(seen) else min(large * 1.2, 1) if not dead else large
        seed += len(groups)


def until_cured(look, ask, at_once, say):
    """What `look(hunt)` finds, made as small as it can be. `hunt` is `ask`, and ends the look at the first cure."""
    def hunt(groups):
        outcomes = []
        while len(outcomes) < len(groups) and 'healthy' not in outcomes:
            outcomes += ask(groups[len(outcomes):len(outcomes) + 4 * at_once])
        if 'healthy' in outcomes:
            raise Cured(groups[outcomes.index('healthy')])
        return outcomes

    try:
        look(hunt)
    except Cured as cured:
        words = cured.args[0]
        say(f'a set of {len(words)} words cures: now it is made smaller')
        shrink(words, ask, at_once)


def draw_from(pages, times, ask, at_once, say):
    """A quick look among words that were harmless so far. Other sets are drawn for another number of `times`."""
    until_cured(lambda hunt: draw([*chain(*pages)], hunt, at_once, times, first=1000 * times), ask, at_once, say)


def larger_and_larger(stages, ask, at_once, say):
    """Looks in larger and larger sets. `stages` is [(name, whether its words were harmless in small
    groups, [words of a page, ...])], the most harmless first."""
    def look(hunt):
        living, killers = [], []
        for name, harmless, pages in stages:
            draw([*chain(*living, *pages)] if harmless else [], hunt, at_once, DRAWS)
            living, more = grow(living, pages, hunt, at_once) if harmless else (living, pages)
            killers += more
            # What killed a small set may be harmless in a larger one, which has the words that belong to it. So it
            # is tried again in halves, each alone beside the large set; what never was harmless, until it is single words.
            while killers:
                halves = [half for part in killers for half in (part[:len(part) // 2], part[len(part) // 2:]) if half]
                seen = hunt([[*chain(*living), *half] for half in halves])
                living, more = grow(living, [half for half, outcome in zip(halves, seen) if outcome == 'sick'], hunt, at_once)
                killers = more + [half for half, outcome in zip(halves, seen) if outcome != 'sick']
                if harmless or all(len(part) == 1 for part in killers):
                    break
            say(f'a set of {sum(map(len, living))} words, {name}, is survived and stays sick; {sum(map(len, killers))} words kill it')
            draw([*chain(*living)], hunt, at_once, DRAWS)
            # Of two words that only kill together, the one that came last was left out. Now it comes first.
            if killers:
                grow([], killers + living, hunt, at_once)
    until_cured(look, ask, at_once, say)
