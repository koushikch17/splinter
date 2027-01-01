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
from fault_machine import health, make, pair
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
    stack = pages[stacks[0]]
    outside = [at for at in pointing if at // 4096 != stacks[0] // 4096 and at not in record]
    print('words elsewhere that point into it:', *(f'{at:#x}: healthy {value(h, at):x} sick {value(s, at):x},' for at in outside))
    # Who waits for a client has a list head that points to it twice. The others are of Linux's tree of timers.
    queue = [at for at in outside if any(value(h, at) == value(h, at + side) and at + side in outside for side in (8, -8))]
    links = [at for at in outside if at not in queue and value(h, at) - top < 0xd0]
    near = [at for page in pages.values() for at in page if any(-64 <= at - link <= 64 for link in links)]
    timers = [at for page in pages.values() for at in page if any(at // 4096 == link // 4096 for link in links)]
    core = [at for at in record if at - name in (STATE, STACK, -576)]
    good = []
    for what, words in {
            'the 3 words of the record, and the stack': [*core, *stack],
            'and the list of who waits for a client': [*core, *stack, *queue],
            'the same with the whole record': [*record, *stack, *queue],
            '3 words, stack, list, links of the timers': [*core, *stack, *queue, *links],
            '3 words, stack, list, timers': [*core, *stack, *queue, *links, *near],
            '3 words, stack, list, every word on the pages of the timers': [*core, *stack, *queue, *timers],
            'the same without the list': [*core, *stack, *timers],
            'the whole record, stack, list, every word on the pages of the timers': [*record, *stack, *queue, *timers],
            'only the pages of the timers': timers, 'only the list': queue}.items():
        words = sorted(set(words))
        seen = ask([words] * 4)
        print(f'{what}: {len(words)} words on {len({at // 4096 for at in words})} pages: {seen}', flush=True)
        good += [words] * (seen.count('healthy') >= 3)
    for whole in good[:1]:
        few = shrink(whole, ask, AT_ONCE)
        print(f'the fewest that cure: {len(few)} words on {len({at // 4096 for at in few})} pages, {sum(address(value(h, at)) for at in few)} of them addresses: {ask([few] * 8)}')
        for at in few:
            where = f'record {at - name:+d}' if at in record else 'stack' if at in stack else 'list' if at in queue else 'timers'
            print(f'  {at:#x} {where}: sick {value(s, at):016x}, healthy {value(h, at):016x}')
    print(f'{next(count)} machines')


if __name__ == '__main__':
    sys.exit(main())
