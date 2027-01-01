#!/usr/bin/env python3
"""How often the groups of the search that hold the speaker's cure do cure, and which words hide it when they do not.

usage: sudo -E env PATH=$PATH python3 speaker/measure_groups.py [--at-once 4]

The cure is known here, so nothing is searched. The groups are those that the search would try."""
import argparse
import itertools
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import test_speaker
from speaker_machine import health, make, pair
from search import pieces, search
from splinter_mix import Copy, Failed, differing, end, memory_of, start_id, vx

say, number = test_speaker.say, test_speaker.number
CURE = ('0000010100000008', '0001010100000008')
TIMES = 4


def rounds(pages, values):
    """Every round of the search with its groups, when each group stays sick."""
    asked, found = [], []

    def told(line):
        found.append((line.split(': ')[0], list(asked)))
        asked.clear()
    search(pages, lambda group: asked.append(group) or 'sick', 1, say=told, values=values)
    return [(name, groups) for name, groups in found if 'groups' in name]


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--at-once', type=int, default=4)
    at_once = options.parse_args().at_once
    machine, points = make(), []
    try:
        points += pair(machine)
        healthy, sick = points
        began = start_id(machine)
    finally:
        end(machine)
    try:
        h, s = memory_of(healthy, 'speaker-memory'), memory_of(sick, 'speaker-memory')
        pages, numbers = differing(h, s), itertools.count()
        known = {at: (int(number(s, at), 16), int(number(h, at), 16)) for page in pages.values() for at in page}
        say(f'{len(pages)} pages and {len(known)} words differ')

        def trial(changed):
            try:
                with Copy(sick, f'speaker-copy-{next(numbers)}', pieces(changed, h), wait=10) as copy:
                    outcome, why = health(copy.id, 15) if copy.running else ('void', copy.why)
                    if outcome != 'void' and start_id(copy.id) != began:
                        return 'void: started again'
                    return 'died: ' + why if 'programs run' in why else outcome + (': ' + why[-120:] if why else '')
            except Failed as failed:
                return f'void: {failed}'[:120]

        with ThreadPoolExecutor(at_once) as pool:
            def times(words, count=TIMES):
                return dict(Counter(pool.map(trial, [words] * count)))

            cures = [at for at in known if (number(s, at), number(h, at)) == CURE]
            for at in cures:
                say(f'{at:#x} alone: {times([at], 8)}')
            for at in cures:
                beside = [word for word in pages[at // 4096 * 4096] if abs(word - at) <= 64]
                say('words near it:', ' '.join(f'{word - at:+d}:{number(s, word)}>{number(h, word)}' for word in beside))
                for name, groups in rounds(pages, known.get):
                    place, group = next(((n, group) for n, group in enumerate(groups, 1) if at in group), (0, None))
                    if not group:
                        say(f'{name}: it is in no group')
                        continue
                    seen = times(group)
                    say(f'{name}: it is in group {place} with {len(group)} words of {len({word // 4096 for word in group})} pages: {seen}')
                    if seen.get('healthy') == TIMES:
                        continue
                    # What hides it: each page of the group beside the cure, then the words of those pages.
                    parts = {}
                    for word in group:
                        if word != at:
                            parts.setdefault(word // 4096, []).append(word)
                    answers = list(pool.map(trial, [[at, *part] for part in parts.values()]))
                    for (page, part), answer in zip(parts.items(), answers):
                        if answer == 'healthy':
                            continue
                        say(f'     with the {len(part)} words of page {page * 4096:#x}{" (its own)" if page == at // 4096 else ""}: {answer}')
                        while len(part) > 1:      # halves, as long as one of them still hides it
                            half = len(part) // 2
                            both = [part[:half], part[half:]]
                            told = list(pool.map(trial, [[at, *one] for one in both]))
                            hides = [one for one, answer in zip(both, told) if answer != 'healthy']
                            if not hides:
                                break
                            part, answer = hides[0], told[both.index(hides[0])]
                        say('       ', ' '.join(f'{word:#x}:{number(s, word)}>{number(h, word)}' for word in part[:4]), f'({len(part)} words)', answer)
    finally:
        for point in points:
            vx('point', 'remove', point)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'measure_groups: {failed}')
