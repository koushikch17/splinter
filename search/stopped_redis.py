#!/usr/bin/env python3
"""Asks whether a stopped Redis can be cured by memory at all. This is no search: it knows Linux and where to look.

A program that waits for a client sleeps in epoll; a stopped one sleeps where Linux carries out the signal. Both
wake the same way: somebody finds the thread in a list, and its state says that it may be woken. A stopped thread
that is woken sees that no signal is left and goes on. So it needs its healthy state and its healthy entry in
epoll's list, and can stay where it sleeps. Its stack is not taken over, apart from that entry. That wakes it, but
Linux then still has it down as stopped, and never wakes it for a signal again. So that note is taken over too.

Each set is tried in four copies. Parts of the set are left out as well, to see that each is needed."""
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ('', '../mixed', '../faults'):
    sys.path.insert(0, os.path.join(HERE, folder))
from fault_machine import health, inside, make, pair
from search import pieces
from splinter_mix import Copy, Failed, capture, differing, end, memory_of, start_id, vx
from virtax_runner import trouble

STATE, JOB, STACK, PROGRAM = -2016, -576, 1128, range(16, 256, 8)      # where Linux 6.18.66 keeps them, counted from the thread's name
TIMER = 0xc0                               # epoll's timer, counted from where the stack of a waiting thread ends
TIMES = AT_ONCE = 4
NAME = 'stopped-redis'
TROUBLE = re.compile(rb'BUG: |Oops: |RIP: 00|Kernel panic - |WARNING: CPU: |watchdog: BUG|rcu: INFO')


def value(memory, at):
    return int.from_bytes(memory[at:at + 8], 'little')


class Pair:
    """The two memories, and where in them the thread of Redis and epoll's list are."""

    def __init__(self, healthy, sick):
        self.points = {'healthy': healthy, 'sick': sick}
        h, s = self.healthy, self.sick = [bytes(memory_of(point, f'{NAME}-memory')) for point in (healthy, sick)]
        self.pages = pages = differing(h, s)
        found, at = [], -1
        while (at := s.find(b'redis-server\0', at + 1)) >= 0:
            if at % 8 == 0 and value(s, at + STATE) & 0xffffffff == 0x104 and value(h, at + STATE) & 0xffffffff == 1:
                found.append(at)
        if len(found) != 1:
            raise Failed(f'{len(found)} threads of Redis wait in one point and are stopped in the other')
        self.name = name = found[0]
        self.record = [at for page in range(name // 4096 - 1, name // 4096 + 2) for at in pages.get(page * 4096, []) if -2100 <= at - name < 2100]
        self.top, self.sick_top = value(h, name + STACK), value(s, name + STACK)
        low = self.top & ~0x3fff

        # The stack's page is the one where both memories have an address inside Linux where a switched off thread goes on.
        def goes_on(memory, page, top):
            return value(memory, page + (top & 4095) + 48) >= 0xffffffff80000000
        pointing = [at for page in pages.values() for at in page if low <= value(h, at) < low + 0x4000]
        stacks = [page for page in pages if goes_on(h, page, self.top) and goes_on(s, page, self.sick_top) and any(at // 4096 == page // 4096 for at in pointing)]
        if len(stacks) != 1:
            raise Failed(f'{len(stacks)} pages can be the stack')
        self.stack = stacks[0]
        self.outside = [at for at in pointing if at // 4096 != self.stack // 4096 and at not in self.record]
        # A list with one entry points to it twice. Linux's tree of timers points into the stack too, but not so.
        self.list = [at for at in self.outside if any(value(h, at) == value(h, at + side) and at + side in self.outside for side in (8, -8))]
        if len(self.list) != 2:
            raise Failed(f'{len(self.list)} words look like the list, not 2')
        entry = self.stack + value(h, self.list[0]) % 4096
        # The entry: a number for its kind, the thread, what wakes it, the next entry and the one before.
        self.kind, self.entry = entry - 24, [entry - 16, entry - 8, entry, entry + 8]
        # What the threads of a program share for signals. It points back to the thread, 56 bytes from its start.
        thread = value(h, self.entry[0])
        shared = {value(s, name + at) - thread + name + STATE - 24 for at in PROGRAM}
        shared = [at for at in shared if at % 8 == 0 and 0 < at < len(s) - 128 and value(s, at + 56) == thread]
        if len(shared) != 1:
            raise Failed(f'{len(shared)} places can be what the threads share for signals')
        self.shared = [at for at in (shared[0] + 96, shared[0] + 112) if value(h, at) != value(s, at)]

    def sets(self):
        """[(what, words, the healthy memory they are taken from)]"""
        state, job, stack = self.name + STATE, self.name + JOB, self.pages[self.stack]
        seven = [state, *self.entry, *self.list]
        timer = self.stack + self.top % 4096 + TIMER + 0x38
        off = self.healthy[:timer] + bytes(8) + self.healthy[timer + 8:]
        old = [state, job, self.name + STACK, *stack, *self.list]
        return [('the state, the entry and the list', seven, self.healthy),
                ('and that the thread is stopped', [*seven, job], self.healthy),
                ('and that the program is stopped, and by what', [*seven, job, *self.shared], self.healthy),
                ('without the state', seven[1:], self.healthy),
                ('without the list', seven[:-2], self.healthy),
                ('without the entry', [state, *self.list], self.healthy),
                ('and the kind of the entry, where the sick stack keeps a way back', [*seven, self.kind], self.healthy),
                ('the whole stack of a waiting thread', old, self.healthy),
                ('the same, and its timer switched off by hand, which is in neither point', [*old, timer], off)]


class Trials:
    def __init__(self, both, began):
        self.both, self.began, self.count, self.said = both, began, itertools.count(), {}

    def one(self, words, memory, base='sick', kernel=False, signals=False, first=None):
        """What came of a copy. `kernel` asks for Linux's last lines when it did not stay well, `signals` whether
        a copy that serves again still obeys signals."""
        other = {'sick': self.both.healthy, 'healthy': self.both.sick}[base]
        try:
            with Copy(self.both.points[base], f'{NAME}-{next(self.count)}', pieces(sorted(set(words)), memory or other)) as copy:
                if first and copy.running:
                    inside(copy.id, first)
                outcome, why = health(copy.id, 8) if copy.running else ('void', copy.why)
                now = start_id(copy.id)
                if now and now != self.began:
                    return 'its Linux crashed and started again'
                if now and (wrong := trouble(copy, self.began)):
                    outcome, why = f'{outcome}, but', wrong
                if signals and outcome == 'healthy':
                    return f'healthy, {obeys(copy.id)}' + (', but ' + wrong if (wrong := trouble(copy, self.began)) else '')
                if kernel and outcome not in ('healthy', 'sick'):
                    self.said[kernel] = self.last_lines(copy)
                return ('asleep' if outcome == 'sick' else outcome if now else f'hung, {outcome}') + f' {why}'.rstrip()
        except Failed as failed:
            return str(failed)

    def last_lines(self, copy):
        """What Linux wrote last, out of the copy's memory: a machine that hangs cannot be asked."""
        point = None
        try:
            point = capture(copy.id, f'{NAME}-hung')
            memory = memory_of(point, f'{NAME}-hung-memory')
        except Failed as failed:
            return [f'its memory could not be read: {failed}']
        finally:
            if point:
                vx('point', 'remove', point)
        lines = []
        for page in differing(memory, self.both.sick):
            new, before = memory[page:page + 4096], self.both.sick[page:page + 4096]
            if TROUBLE.search(new):
                lines += [line.decode() for line in re.findall(rb'[\x20-\x7e]{12,}', new) if line not in before]
        return lines[:60] or ['Linux wrote nothing new']

    def ask(self, what, words, memory=None, base='sick', signals=False, first=None):
        with ThreadPoolExecutor(AT_ONCE) as pool:
            came = list(pool.map(lambda n: self.one(words, memory, base, what if n == 0 else False, signals, first), range(TIMES)))
        print(f'{what}: {len(set(words))} words: {came}', flush=True)
        for line in self.said.get(what, []):
            print('   ', line)
        return came


def obeys(machine):
    """What a Redis that serves does when it is told to stop, to go on and to end."""
    def told(sign):
        inside(machine, f'kill -{sign} "$(/srv/tool redis)"; sleep 1')      # Redis ends a moment after it is told
        return health(machine, 8)
    stopped, goes_on, ended = (told(sign) for sign in ('STOP', 'CONT', 'TERM'))
    return ', '.join([f'{"stops" if stopped[0] == "sick" else "does not stop"}', f'{"goes on" if goes_on[0] == "healthy" else "does not go on"}',
                      f'{"ends" if "0 of 1 programs" in ended[1] else "does not end"}']) + ' when told'


def heal(machine, both, words):
    """Heals the running machine, after practising on a copy. Then Redis gets signals in the usual way."""
    with tempfile.NamedTemporaryFile('w', suffix='.json') as order:
        json.dump({'machine': machine, 'words': [{'at': at, 'expect': f'{value(both.sick, at):016x}', 'write': f'{value(both.healthy, at):016x}'} for at in words]}, order)
        order.flush()
        done = subprocess.run([sys.executable, os.path.join(HERE, '../heal/safe_heal.py'), machine, '--words', order.name,
                               '--health', os.path.join(HERE, '../faults/health_redis.py')]).returncode
    print(f'the running machine: the heal ended with {done}, and it is', *health(machine), flush=True)
    print('  Redis', obeys(machine), flush=True)


def main(most=None):
    machine, points = make(NAME), []
    try:
        began = start_id(machine)
        points += pair(machine, 'redis-stopped', NAME)
        both = Pair(*points)
        h, s, name = both.healthy, both.sick, both.name
        print(f'the thread: {len(both.record)} words of its record differ; its stack ends at {both.top:#x} healthy, {both.sick_top:#x} sick')
        print('words elsewhere that point into it:', *(f'{at:#x}: healthy {value(h, at):x} sick {value(s, at):x},' for at in both.outside))
        trials = Trials(both, began)
        trials.ask('to compare: a healthy copy, nothing changed', [], base='healthy', signals=True)
        trials.ask('to compare: a sick copy, sent on by a signal and not by memory', [], signals=True, first='kill -CONT "$(/srv/tool redis)"')
        whole = both.sets()[2][1]
        print('the third set:', *(f'\n  {at:#x}: healthy {value(h, at):016x} sick {value(s, at):016x}' for at in whole))
        came = [trials.ask(what, words, memory, signals=number < 3) for number, (what, words, memory) in enumerate(both.sets()[:most])]
        trials.ask('the third set the other way round, in the healthy machine', whole, base='healthy')
        if all(one.startswith('healthy') for one in came[2]):
            heal(machine, both, whole)
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)


if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1]) if sys.argv[1:] else None))      # how many of the sets, when not all
