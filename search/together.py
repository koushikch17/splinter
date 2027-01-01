"""Looks for words that lie far apart and only cure together. `search` asks for it when no single place cures.

It builds one large set of healthy words that the sick machine survives, and leaves out what kills it. When such
a set cures, all the words that are needed are in it. Then it is made smaller for as long as it still cures."""

class Limit(Exception):
    """No more machines may be tried."""


class Cured(Exception):
    """Some set cured. That is all we want to know of a large set."""


def edge(items, changed, at_once):
    """The number n for which items[:n] does not count as changed and items[:n + 1] does. None of them does
    not, and all of them do. `changed(numbers)` says for which numbers of items it does."""
    low, high = 0, len(items)
    while high - low > 1:
        cuts = sorted({low + (high - low) * n // (at_once + 1) for n in range(1, at_once + 1)} - {low})
        seen = changed(cuts)
        first = next((n for n, yes in enumerate(seen) if yes), len(cuts))
        low, high = cuts[first - 1] if first else low, cuts[first] if first < len(cuts) else high
    return low


def shrink(words, ask, at_once):
    """The fewest of these words that still cure. Each round finds the last word that is needed beside those found so
    far. Whatever does not cure, whether sick, void or died, only says that a needed word is missing."""
    words, needed = sorted(words), []
    while ask([needed])[0] != 'healthy':
        n = edge(words, lambda cuts: [outcome == 'healthy' for outcome in ask([needed + words[:cut] for cut in cuts])], at_once)
        needed, words = needed + [words[n]], words[:n]
    while len(needed) > 1:
        fewer = [needed[:n] + needed[n + 1:] for n in range(len(needed))]
        good = next((one for one, outcome in zip(fewer, ask(fewer)) if outcome == 'healthy'), None)
        if not good:
            break
        needed = good
    return sorted(needed)


def grow(living, pages, ask, at_once):
    """`living` with every page that it survives, and the pages that it does not."""
    killers = []
    def killed(groups):
        return [outcome in ('died', 'void') for outcome in ask(groups)]

    while pages:
        if not killed([living + sum(pages, [])])[0]:
            return living + sum(pages, []), killers
        n = edge(pages, lambda cuts: killed([living + sum(pages[:cut], []) for cut in cuts]), at_once)
        living = living + sum(pages[:n], [])
        killers.append(pages[n])
        pages = pages[n + 1:]
    return living, killers
