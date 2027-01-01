#!/usr/bin/env python3
"""Asks whether a stopped Redis can be cured by memory at all. This is no search: it knows Linux and where to look.

A stopped thread sleeps in another place of Linux than one that waits for a client. So it takes the healthy
words of the thread's record, of its stack inside Linux, and every word that points into that stack."""
import itertools
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ('', '../mixed', '../faults'):
    sys.path.insert(0, os.path.join(HERE, folder))
from fault_machine import health, inside, make, pair
from search import address, pieces
from splinter_mix import Copy, Failed, differing, end, memory_of, start_id, vx
from together import shrink

STATE, STACK = -2016, 1128      # where Linux 6.18.66 keeps them, counted from the thread's name
AT_ONCE = 4


def main():
    machine, points = make('words-look'), []
    try:
        began = start_id(machine)
        points += pair(machine, 'redis-stopped', 'words-look')
        look(*points, began)
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


def look(healthy, sick, began):
    h, s = (memory_of(point, 'words-look-memory') for point in (healthy, sick))
    pages, count = differing(h, s), itertools.count()

    def value(memory, at):
        return int.from_bytes(memory[at:at + 8], 'little')

    def trial(words):
        try:
            with Copy(sick, f'words-look-{next(count)}', pieces(words, h)) as copy:
                outcome, why = health(copy.id, 8) if copy.running else ('void', '')
                if outcome != 'void' and start_id(copy.id) != began:
                    return 'void'
                return 'died' if 'programs run' in why else outcome
        except Failed:
            return 'void'

    def ask(groups):
        with ThreadPoolExecutor(AT_ONCE) as pool:
            return list(pool.map(trial, groups))

    name, at = None, -1
    while (at := s.find(b'redis-server\0', at + 1)) >= 0:
        if at % 8 == 0 and value(s, at + STATE) & 0xffffffff == 0x104 and value(h, at + STATE) & 0xffffffff == 1:
            name = at
    record = [at for page in range(name // 4096 - 1, name // 4096 + 2) for at in pages.get(page * 4096, []) if -2100 <= at - name < 2100]
    top = value(h, name + STACK)
    low = top & ~0x3fff
    print(f'the record of the thread at {name:#x}: {len(record)} words differ; its stack: healthy {top:#x}, sick {value(s, name + STACK):#x}')
    # The stack's page is the one where both memories have an address inside Linux where a switched off thread goes on.
    def goes_on(memory, page, top):
        return value(memory, page + (top & 4095) + 48) >= 0xffffffff80000000
    pointing = [at for page in pages.values() for at in page if low <= value(h, at) < low + 0x4000]
    stacks = [page for page in pages if goes_on(h, page, top) and goes_on(s, page, value(s, name + STACK)) and any(at // 4096 == page // 4096 for at in pointing)]
    print('pages that can be its stack:', [(hex(page), len(pages[page])) for page in stacks])
    for page in stacks:
        stack = pages[page]
        outside = [at for at in pointing if at // 4096 != page // 4096 and at not in record]
        print(f'words elsewhere that point into it: {len(outside)}', *(f'{at:#x}: {value(h, at):x} / {value(s, at):x}' for at in outside))
        whole = sorted({*record, *stack, *outside})
        sets = {'record, stack and the words that point into it': whole, 'without the record': [*stack, *outside],
                'without the stack': [*record, *outside], 'without the words elsewhere': [*record, *stack],
                'without addresses': [at for at in whole if not address(value(h, at))]}
        good = False
        for what, words in sets.items():
            seen = ask([words] * 4)
            good = good or (words is whole and seen.count('healthy') >= 3)
            print(f'{what}, {len(words)} words: {seen}', flush=True)
        if good:
            few = shrink(whole, ask, AT_ONCE)
            print(f'the fewest that cure: {len(few)} words on {len({at // 4096 for at in few})} pages, {sum(address(value(h, at)) for at in few)} of them addresses: {ask([few] * 8)}')
            for at in few:
                where = f'record {at - name:+d}' if at in record else 'stack' if at in stack else 'elsewhere'
                print(f'  {at:#x} {where}: sick {value(s, at):016x}, healthy {value(h, at):016x}')
            with Copy(sick, 'words-look-last', pieces(few, h)) as copy:
                print(inside(copy.id, 'for t in /proc/$(/srv/tool redis)/task/*; do echo "$(<$t/comm) $(cut -d" " -f3 <$t/stat)"; done'))
    print(f'{next(count)} machines')


if __name__ == '__main__':
    sys.exit(main())
