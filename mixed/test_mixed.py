#!/usr/bin/env python3
"""Tests mixed machines on a real virtax: one value is planted, then swapped both ways.

usage: sudo -E env PATH=$PATH python3 mixed/test_mixed.py     (after: . ~/splinter.env)

A machine prints a text from its memory again and again. It is saved once while the
text ends in AAAAAAAA (healthy) and once while it ends in BBBBBBBB (sick). Mixed
machines must then print what the eight bytes put into them say."""
import random
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from splinter_mix import Copy, Failed, WORD, capture, differing, end, memory_of, mix_file, start_id, vx, waited

IMAGE = 'docker.io/library/busybox:1.37'
TIMES = 8
AT_ONCE = 6
PROGRAM = 'printf "FLAG$(head -c 8 /dev/urandom | od -An -tx1 | tr -d " \\n")....AAAAAAAA" > /dev/shm/f; while :; do cat /dev/shm/f; echo; usleep 200000; done'
SET = 'printf {0} | dd of=/dev/shm/f bs=8 seek=3 conv=notrunc 2>/dev/null'
failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def flags(copy):
    return [line for line in copy.lines() if 'FLAG' in line]


def said(copy):
    """The letter a running machine prints now, or 'none' when it prints nothing new."""
    if not copy.running:
        return 'none'
    before = len(flags(copy))
    new = waited(lambda: flags(copy)[before:], 4)
    return new[-1][-1] if new else 'none'


def main():
    started = time.monotonic()
    disk = vx('disk', 'from-image', IMAGE, '--name', 'mixed-test')['id']
    vx('disk', 'wait', disk, wait=120)
    source = vx('machine', 'create', disk, '--name', 'mixed-test', '--cpus', '1', '--memory', '512M', '--wait', '--', 'sh', '-c', PROGRAM)['id']
    points = []
    try:
        time.sleep(1)
        healthy = capture(source, 'mixed-healthy')
        points.append(healthy)
        vx('machine', 'exec', source, '--', 'sh', '-c', SET.format('BBBBBBBB'))
        time.sleep(1)
        sick = capture(source, 'mixed-sick')
        points.append(sick)
        test(healthy, sick, start_id(source))
    finally:
        end(source)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', f'in {time.monotonic() - started:.0f} s')
    return bool(failures)


def test(healthy, sick, began):
    h, s, again = (memory_of(point, 'mixed-memory') for point in (healthy, sick, sick))
    check('a point read twice is the same', s == again)
    pages = differing(h, s)
    words = [at for page in pages.values() for at in page]
    text = [at for at in words if s[at - 24:at - 20] == b'FLAG' and h[at:at + WORD] == b'A' * 8 and s[at:at + WORD] == b'B' * 8]
    # The text is also left in buffers: the file's own page starts with it and holds nothing after it.
    own = [at for at in text if at % 4096 == 24 and not any(h[at + WORD:(at | 4095) + 1])]
    check('the planted word is found', len(own) == 1, f'{len(pages)} pages and {len(words)} words differ')
    at = own[0]
    cure, spoil = [(at, h[at:at + WORD])], [(at, s[at:at + WORD])]
    elsewhere = {place // 4096 for place in text}
    others = random.Random(3).sample([word for word in words if word // 4096 not in elsewhere], TIMES)

    asked = [(name, point, parts) for name, point, parts in (
        ('healthy, nothing put in', healthy, []), ('sick, nothing put in', sick, []),
        ('sick with the healthy word', sick, cure), ('healthy with the sick word', healthy, spoil)) for _ in range(TIMES)]
    asked += [('sick with one other word', sick, [(word, h[word:word + WORD])]) for word in others]

    def trial(numbered):
        number, (name, point, parts) = numbered
        with Copy(point, f'mixed-{number}', parts) as copy:
            letter = said(copy)
            return name, letter if start_id(copy.id) == began else "started again"

    seen = {}
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for name, letter in pool.map(trial, enumerate(asked)):
            seen.setdefault(name, Counter())[letter] += 1
    for name, letter in (('healthy, nothing put in', 'A'), ('sick, nothing put in', 'B'),
                         ('sick with the healthy word', 'A'), ('healthy with the sick word', 'B')):
        check(f'{name}: {letter}, {TIMES} of {TIMES}', seen[name] == {letter: TIMES}, dict(seen[name]))
    name = 'sick with one other word'
    check(f'{name}: never cured', seen[name]['A'] == 0, dict(seen[name]))

    for what, raw in (('an address outside the memory', mix_file([(1 << 40, b'x' * 8)])),
                      ('an address that is no word', mix_file([(at + 4, b'x' * 8)])),
                      ('a file cut short', mix_file(cure)[:-1])):
        with Copy(sick, 'mixed-wrong', raw=raw, wait=6) as copy:
            check(f'{what} stops the start', not copy.running and copy.done is None)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_mixed: {failed}')
