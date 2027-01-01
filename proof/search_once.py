"""Splinter's search on a given Envoy machine: two points, one word. The steps are those of envoy/test_envoy.py, which also tries the word both ways."""
import itertools
import os
import sys

import attached

sys.path.insert(1, os.path.join(attached.ROOT, 'search'))


def search_envoy(envoy, say, at_once=2):
    """[(address, sick value, healthy value)]. The machine is healthy again when this returns: the word is healed in it."""
    from envoy_machine import health
    from search import pieces, search
    from splinter_mix import WORD, Copy, Failed, capture, differing, memory_of, start_id, vx
    sys.path.insert(1, os.path.join(attached.ROOT, 'heal'))
    from safe_heal import heal
    machine, points, names, began = envoy.machine, [], itertools.count(), start_id(envoy.machine)

    def value(memory, at):
        return f'{int.from_bytes(memory[at:at + WORD], "little"):016x}'
    try:
        points.append(capture(machine, 'proof-healthy'))
        envoy.bug()
        if envoy.health() != 'sick':
            raise Failed('the bug did not come')
        points.append(capture(machine, 'proof-sick'))
        h, s = (memory_of(point, 'proof-memory') for point in points)
        pages = differing(h, s)
        say(f'{sum(map(len, pages.values()))} words differ')

        def trial(changed):
            try:
                with Copy(points[1], f'proof-copy-{next(names)}', pieces(changed, h), wait=15) as copy:
                    outcome, why = health(copy.id, 5) if copy.running else ('void', '')
                    if outcome != 'void' and start_id(copy.id) != began:
                        return 'void'
                    return 'died' if 'programs run' in why else outcome
            except Failed:
                return 'void'
        found = search(pages, trial, at_once, say=say, values=lambda at: [int.from_bytes(memory[at:at + WORD], 'little') for memory in (s, h)])
        words = [(at, value(s, at), value(h, at)) for at in found or []]
        say('found', words)
        if words and (heal(machine, words) is None or envoy.health() != 'healthy'):
            raise Failed('the word does not heal the machine itself')
        return words
    finally:
        for point in points:
            vx('point', 'remove', point)
