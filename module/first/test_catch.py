#!/usr/bin/env python3
"""Lets pages of memory fail that two machines share, first as Linux handles it and then with our hook in place.

The failure is simulated: Linux is told that the page failed (hard_offline_page), which is what it is told when
a memory chip reports one. usage: sudo python3 module/first/test_catch.py FOLDER     (after build.sh and load.sh)"""
import struct
import subprocess
import sys
from collections import Counter

from common import check, counted, failures, kernel_says, make, monitors, trouble, whole
from splinter_mix import Copy, capture, end, start_id, vx

PAGE = 4096
TIMES = 50
POISONED = 1 << 19      # KPF_HWPOISON


def frames(process, places):
    """The page frames a monitor has mapped of its machine's memory: {offset: (frame, address)}."""
    found = {}
    with open(f'/proc/{process}/pagemap', 'rb') as file:
        for start, stop, offset in places:
            file.seek(start // PAGE * 8)
            entries = file.read((stop - start) // PAGE * 8)
            for number, (entry,) in enumerate(struct.iter_unpack('<Q', entries)):
                if entry >> 63 and entry & ((1 << 55) - 1):
                    found[offset + number * PAGE] = (entry & ((1 << 55) - 1), start + number * PAGE)
    return found


def frame_at(process, address):
    with open(f'/proc/{process}/pagemap', 'rb') as file:
        file.seek(address // PAGE * 8)
        return struct.unpack('<Q', file.read(8))[0] & ((1 << 55) - 1)


def content(process, address):
    with open(f'/proc/{process}/mem', 'rb') as file:
        file.seek(address)
        return file.read(PAGE)


def poisoned(frame):
    with open('/proc/kpageflags', 'rb') as file:
        file.seek(frame * 8)
        return bool(struct.unpack('<Q', file.read(8))[0] & POISONED)


def fail(frame):
    """Tells Linux that the page failed. What it says back: 0, or the number of its error."""
    with open('/sys/devices/system/memory/hard_offline_page', 'wb', buffering=0) as file:
        try:
            file.write(hex(frame * PAGE).encode())
        except OSError as error:
            return error.errno
    return 0


def parameter(name, value=None):
    with open(f'/sys/module/virtax_catch/parameters/{name}', 'r' if value is None else 'w') as file:
        return int(file.read()) if value is None else file.write(str(value))


def main():
    folder = sys.argv[1]
    machine, points = make('catch-test'), []
    try:
        points.append(capture(machine, 'catch'))
        before = set(monitors())
        with Copy(points[0], 'catch-1') as one, Copy(points[0], 'catch-2') as two:
            check('two copies of one point run', one.running and two.running, one.why + two.why)
            check('both have their memory right', whole(one.id) and whole(two.id))
            run(folder, one, two, {process: places for process, places in monitors().items() if process not in before})
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


def run(folder, one, two, mine):
    maps = {process: frames(process, places) for process, places in mine.items()}
    maps = {process: found for process, found in maps.items() if found}
    check('two monitors have the copies\' memory mapped', len(maps) == 2, {process: len(found) for process, found in maps.items()})
    if len(maps) != 2:
        return
    (first, left), (second, right) = maps.items()
    often = Counter(frame for frame, _ in left.values())
    shared = [(left[at][0], left[at][1], right[at][1]) for at in sorted(left.keys() & right.keys())
              if left[at][0] == right[at][0] and often[left[at][0]] == 1]      # the page of zeros is there many times
    check('the copies share pages of memory', len(shared) > TIMES, f'{len(shared)} pages')
    shared = [(frame, a, b) for frame, a, b in shared if any(content(first, a))]
    check('and can lose some that hold data', len(shared) > TIMES, len(shared))
    began = start_id(one.id), start_id(two.id)

    # As it is today. This page stays marked as failed, so it is not used below.
    lost = shared.pop()
    said = len(kernel_says())
    error = fail(lost[0])
    lines = [line for line in kernel_says()[said:] if 'emory failure' in line]
    print(f'     without the hook: error {error}, marked as failed: {poisoned(lost[0])}')
    for line in lines:
        print('     Linux:', line)
    check('without the hook Linux gives the page up', error != 0 and poisoned(lost[0]))

    said = len(kernel_says())
    loaded = subprocess.run(['insmod', f'{folder}/catch/virtax_catch.ko'], capture_output=True, text=True)
    check('the hook is in place', loaded.returncode == 0, loaded.stderr.strip())
    if loaded.returncode:
        return
    # The machines run on: one that writes to a shared page gets a page of its own there, and shares it no more.
    good, same, written = 0, 0, 0
    for frame, a, b in shared[:TIMES]:
        was = content(first, a)
        parameter('mine', frame)
        good += fail(frame) == 0 and not poisoned(frame)
        now = content(first, a), content(second, b)
        if frame_at(first, a) == frame == frame_at(second, b):
            same += now == (was, was)
        else:
            written += 1
    check('with the hook we hear of each first, and Linux leaves the page alone', good == TIMES == parameter('caught'), f'{good} of {TIMES}')
    check('both machines still read the same there, where neither wrote meanwhile', same + written == TIMES and same >= TIMES * 0.8, f'{same} the same, {written} written')
    parameter('mine', 0)
    other = shared[TIMES]
    check('a page that is not ours still goes to Linux', fail(other[0]) != 0 and poisoned(other[0]) and parameter('caught') == TIMES)
    check('the hook can be taken out again', subprocess.run(['rmmod', 'virtax_catch']).returncode == 0)
    check('both machines still run and have their memory right', (start_id(one.id), start_id(two.id)) == began and whole(one.id) and whole(two.id),
          f'{counted(one.id)} {counted(two.id)}')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])


if __name__ == '__main__':
    sys.exit(main())
