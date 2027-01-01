#!/usr/bin/env python3
"""Swaps the module's brain 100 times while machines run, copies start, points come and go, layers merge and memory is put away.

usage: sudo python3 module/live/test_swap.py FOLDER [--swaps 100]     (after build.sh and load.sh)

It goes on past the swaps asked for, up to --most seconds, until both brains were called in every way of EXPECTED."""
import argparse
import fcntl
import itertools
import os
import re
import statistics
import struct
import sys
import threading
import time
import traceback

sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'first'))
import swap
from common import check, counted, failures, inside, make, monitors, trouble
from splinter_mix import Copy, Failed, capture, end, start_id, vx, waited

BRAINS = ('virtax_brain_a', 'virtax_brain_b')
# The ways in that this test must reach in both brains. The orders: 2 create, 4 map, 5 freeze, 8 holds, 9 remove, 10 forget,
# 11 put away, 12 held, 13 merge, 16 regions.
EXPECTED = ('fault mkwrite mmap memory_open memory_release take seal release control_2 control_4 control_5 control_8 control_9 '
            'control_10 control_11 control_12 control_13 control_16 away_work away_listed').split()
# The ones it may or may not reach. They are printed, and no check counts on them. 1 import, 3 export, 6 written, 7 receive,
# 14 read, 15 write.
OTHERS = ('control_1 control_3 control_6 control_7 control_14 control_15 storage_open storage_release outgoing incoming pages finish '
          'storage_read storage_write away_flush').split()
POINTS = 20           # at least so many points of one machine: virtax merges its layers once there are more than 8
MIB = 1 << 20
NO_LIMIT = 2**64 - 1
MORE_TROUBLE = re.compile(r'blocked for more than|\bstall|UBSAN|refcount|KASAN|put-away file failed|records lost')
# Besides the 16 MiB of common.py, a file that is read only now and then, so that its pages are put away in between.
COLD = 'dd if=/dev/urandom of=/m/cold bs=1M count=24 2>/dev/null && md5sum </m/cold >/m/cold.want && echo made'
# It names the file that is wrong, so that wrong bytes and no answer are never taken for each other.
SAME = ('w=; md5sum </m/a | cmp -s - /m/want || w="$w a"; md5sum </m/cold | cmp -s - /m/cold.want || w="$w cold"; '
        '[ -z "$w" ] && echo same || echo "WRONG BYTES in$w"')
LONG = 180            # how long a machine may take for an answer while half its memory is on the disk and points are taken without a break
# Linux in the machine gives free memory back about 2 seconds after the file is gone.
LARGE = 'dd if=/dev/zero of=/m/large bs=1M count=32 2>/dev/null && rm /m/large && sleep 3 && echo freed'


answers = []          # how long each look at the files took


refusals = []         # virtax runs no command in a machine at the moment it takes a point of it, also without any swap


def ask(machine, command):
    """What a command in the machine says. One that virtax would not start, or that failed, is tried again for LONG seconds."""
    began = time.monotonic()
    while not (said := inside(machine, command, LONG)) and time.monotonic() - began < LONG:
        refusals.append(1)
        time.sleep(0.5)
    return said or f'no answer in {time.monotonic() - began:.0f} s'


def files(machine):
    """same, WRONG BYTES with the file's name, or that no answer came."""
    began = time.monotonic()
    said = ask(machine, SAME)
    answers.append(time.monotonic() - began)
    return said


class Control:
    """The two orders about putting memory away, as worker/kernel/zig/abi.zig has them."""

    def __init__(self):
        self.device = os.open('/dev/virtax-control', os.O_RDWR | os.O_CLOEXEC)

    def order(self, number, body):
        body = bytearray(body)
        fcntl.ioctl(self.device, 3 << 30 | len(body) << 16 | ord('x') << 8 | number, body)
        return body

    def put_away(self, path='', keep=NO_LIMIT):
        """Holds at most `keep` bytes in memory and puts the rest into the file. Without a path it lets the file go."""
        answer = self.order(11, struct.pack('<4096s3Q2I', path.encode(), keep, 0, 0, 0, 0))
        refused = struct.unpack_from('<I', answer, 4096 + 24)[0]
        if refused:
            raise Failed(f'the module does not put memory away in {path}: failure {refused}')

    def held(self):
        return dict(zip(('in_memory', 'put_away', 'room', 'layers', 'regions'), struct.unpack('<5Q', self.order(12, bytes(40)))))


def total(held):
    return held['in_memory'] + held['put_away']


def follow(log, lines, ended):
    """Keeps every line of Linux's log from now on. dmesg would lose the oldest ones when the log is full."""
    while True:
        try:
            record = os.read(log, 16384).decode(errors='replace')
        except BlockingIOError:
            if ended.is_set():
                return
            ended.wait(0.2)
            continue
        except BrokenPipeError:
            lines.append('records lost: the log was faster than this test')
            continue
        level, text = record.split(';', 1)
        if int(level.split(',')[0]) < 8:      # Linux itself, not a program that writes to its log
            lines.append(text.split('\n')[0])


def missing(calls, ways=EXPECTED):
    return [f'{way} in {brain}' for brain in BRAINS for way in ways if not calls.get(brain, {}).get(way)]


def run(options, control, helper, stop, died):
    """The test itself. What it makes is in `options.made` and `options.points`, and main removes it."""
    machine = make('live-swap')
    options.made.append(machine)
    if inside(machine, COLD, 60) != 'made':
        raise Failed('the machine could not make its second file')
    began, before, first = start_id(machine, 20), set(monitors()), counted(machine)
    options.points.append(capture(machine, 'live-start'))
    copies, points, freed, wrong, moved = [], [], [], [], {'out': 0, 'back': 0}
    start = control.held()['in_memory']
    tight = max(start // 2, 32 * MIB)

    def start_copies():      # new machines fault on all they touch
        for number in itertools.count():
            if stop.is_set():
                return
            try:
                with Copy(options.points[0], f'live-copy-{number}', wait=60) as copy:
                    said = files(copy.id) if copy.running else 'not running'
                    copies.append('same' if said == 'same' else f'{copy.id} {copy.why} {said}')
            except Failed as failed:
                wrong.append(str(failed))
                stop.wait(1)

    def take_points():      # each adds a layer to the machine's memory. Once its point is gone, the layer may be merged
        while not stop.is_set():
            try:
                vx('point', 'remove', capture(machine, 'live-during'), wait=60)
                points.append(1)
            except Failed as failed:
                wrong.append(str(failed))
                stop.wait(1)

    def free_memory():      # the large file is given back to the module, and the cold one comes back from the disk
        while not stop.is_set():
            freed.append((ask(machine, LARGE), files(machine)))

    def put_memory_away():      # the limit goes down and up, and what is away is looked at ten times a second
        was = control.held()
        for number in itertools.count():
            if stop.is_set():
                return
            if number % 20 == 0:
                control.put_away(options.away, start if number % 40 else tight)
            now = control.held()
            change = now['put_away'] - was['put_away']
            if change > 0:
                moved['out'] += change
            elif now['layers'] == was['layers'] and total(now) >= total(was):      # else the memory may be gone, not back
                moved['back'] -= change
            was = now
            stop.wait(0.1)

    swap.write('check_always', 'Y')      # the gate looks at each page, and these brains are right: it must say so
    looked = {what: int(swap.read(f'pages_{what}')) for what in ('checked', 'unsure', 'wrong')}
    swaps_before, ends, drains, away_at_swap = int(swap.read('swaps')), [], [], 0
    helpers = [helper(work) for work in (put_memory_away, start_copies, take_points, free_memory)]
    until, turn = time.monotonic() + options.most, itertools.cycle((*BRAINS, swap.BUILT_IN))
    if options.still:      # the same load without a swap, to compare with
        stop.wait(options.still)
        stop.set()
        for thread in helpers:
            thread.join(3 * LONG)
        check('without a swap: files and copies were right each time', bool(freed) and all(pair == ('freed', 'same') for pair in freed)
              and bool(copies) and set(copies) == {'same'} and not wrong, f'{freed} {copies} {wrong[:2]}')
        print(f'     a look at the 40 MiB of files took {statistics.median(answers):.1f} s at the median, {max(answers):.1f} s at most, and {len(refusals)} were asked again')
        return
    while not died and time.monotonic() < until:
        name = next(turn)
        ended = swap.to(name)
        ends.append(ended if swap.read('brain') == name else f'{ended}, but the brain is {swap.read("brain")}')
        drains.append(int(swap.read('drain_us')))
        away_at_swap += control.held()['put_away'] > 0
        if ends[-1] != 'done':
            break
        time.sleep(0.3)
        if len(ends) >= options.swaps and len(points) >= POINTS and copies and moved['back'] and not missing(swap.calls()):
            break
    stop.set()
    for thread in helpers:
        thread.join(3 * LONG)

    # Alone now: what is away must come back once nothing limits it any more.
    control.put_away(options.away, tight)
    time.sleep(5)
    control.put_away(options.away)
    away = control.held()['put_away']
    right = files(machine)
    left = control.held()['put_away']
    calls = swap.calls()

    looked = {what: int(swap.read(f'pages_{what}')) - count for what, count in looked.items()}
    swap.write('check_always', 'N')
    check('every page that a machine was given was looked at, and none was called wrong', looked["checked"] > 1000 and not looked['wrong'], looked)

    if swap.read('brain') != swap.BUILT_IN:
        ends.append(swap.to(swap.BUILT_IN))
        drains.append(int(swap.read('drain_us')))
    check(f'every swap ended done, {options.swaps} or more', len(ends) >= options.swaps and set(ends) == {'done'},
          f'{ends.count("done")} of {len(ends)} {[end for end in ends if end != "done"]}')
    check('the module counted the same swaps', int(swap.read('swaps')) - swaps_before == len(ends), swap.read('swaps'))
    check('the built-in brain is back', swap.read('brain') == swap.BUILT_IN and swap.read('state') == 'idle')
    said = {brain: swap.unload(brain) for brain in BRAINS}
    options.loaded.clear()
    check('both brains can be taken out while the machine runs',
          not any(said.values()) and not any(os.path.exists(f'/sys/module/{brain}') for brain in BRAINS), said)

    print('     the ways in that both brains must be called in:', *EXPECTED)
    check('both brains were called in every one of them', not missing(calls), f'NOT REACHED: {missing(calls)}' if missing(calls) else '')
    for brain in BRAINS:
        print(f'     {brain}:', *(f'{way}={count}' for way, count in calls.get(brain, {}).items() if count))
    print('     NOT TESTED, because never called:', *(missing(calls, OTHERS) or ['none']), sep='\n       ')
    merges = [calls.get(brain, {}).get('control_13', 0) for brain in BRAINS]
    check('layers were merged by both brains', min(merges) > 0, f'{merges[0]} and {merges[1]}')
    check('memory was away at swaps, and came back between them', away_at_swap > 0 and moved['back'] > 0,
          f'away at {away_at_swap} of {len(drains)} swaps, {moved["out"] // MIB} MiB went out, {moved["back"] // MIB} MiB came back')
    check('without a limit the rest comes back when it is read, and is right', right == 'same' and left < away,
          f'{away // MIB} -> {left // MIB} MiB away, {right}')

    at_removal = counted(machine)
    waited(lambda: (counted(machine) or (0,))[0] > (at_removal or (0,))[0] + 1, 60)
    after = counted(machine)
    check('the machine goes on without the two, and no check of its memory was wrong',
          bool(first and at_removal and after) and first[0] < at_removal[0] < after[0] and after[1] == 0, f'{first} -> {at_removal} -> {after}')
    check('its files were right each time', bool(freed) and all(pair == ('freed', 'same') for pair in freed),
          f'{len(freed)} times {[pair for pair in freed if pair != ("freed", "same")][:2]}')
    check('it is the same machine in the same process', began is not None and start_id(machine, 20) == began and before and before <= set(monitors()))
    check('every copy started meanwhile had its memory right', bool(copies) and set(copies) == {'same'},
          f'{copies.count("same")} of {len(copies)} {[copy for copy in copies if copy != "same"][:2]}')
    check(f'points were taken and removed, {POINTS} or more', len(points) >= POINTS and not wrong, f'{len(points)} {wrong[:2] or ""}')
    print(f'     {len(ends)} swaps, {len(copies)} copies, {len(points)} points, {sum(merges)} merges in the two, '
          f'{moved["out"] // 4096} pages put away at the least')
    print(f'     a swap waited {statistics.median(drains):.0f} us for the old brain at the median, {max(drains)} us at most')
    print(f'     a look at the 40 MiB of files took {statistics.median(answers):.1f} s at the median, {max(answers):.1f} s at most, and {len(refusals)} were asked again')


def tidy(what, *work):
    """Cleans up as far as it can: one failure must not stop the rest."""
    try:
        work[0](*work[1:])
    except Exception as error:
        check(what, False, error)


def main():
    options = argparse.ArgumentParser()
    options.add_argument('folder')
    options.add_argument('--swaps', type=int, default=100)
    options.add_argument('--most', type=int, default=600, help='seconds the swaps may take in all')
    options.add_argument('--still', type=int, default=0, help='make no swap, only the same load for so many seconds')
    options.add_argument('--away', default='/var/tmp/live-swap-away', help='the file to put memory away in. It must be on a real disk')
    options = options.parse_args()
    options.made, options.points, options.loaded = [], [], []
    control, stop, ended, died, lines, threads = Control(), threading.Event(), threading.Event(), [], [], []
    if control.held()['put_away'] + control.held()['room']:
        sys.exit('test_swap: this server already puts memory away')
    if os.path.exists(options.away):
        sys.exit(f'test_swap: {options.away} is there already')

    def helper(work, *arguments):
        def whole():
            try:
                work(*arguments)
            except BaseException:
                died.append(f'{work.__name__}: {traceback.format_exc()[-500:]}')
        thread = threading.Thread(target=whole, name=work.__name__, daemon=True)
        thread.start()
        threads.append(thread)
        return thread

    log = os.open('/dev/kmsg', os.O_RDONLY | os.O_NONBLOCK)
    os.lseek(log, 0, os.SEEK_END)
    follower = helper(follow, log, lines, ended)
    try:
        for brain in BRAINS:
            swap.load(f'{options.folder}/{brain[-1]}/{brain}.ko')
            options.loaded.append(brain)
        file = os.open(options.away, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        os.posix_fallocate(file, 0, 1024 * MIB)
        os.close(file)
        control.put_away(options.away)
        run(options, control, helper, stop, died)
    except BaseException:
        check('the test came to its end', False, traceback.format_exc())
    finally:
        stop.set()
        if os.path.exists(options.away):
            tidy('the limit could be lifted', control.put_away, options.away)
        for thread in threads[1:]:      # all but the follower, which goes on
            thread.join(60)
        for machine in options.made:
            tidy('the machine could be ended', end, machine)
        for point in options.points:
            tidy('the point could be removed', vx, 'point', 'remove', point)
        if options.loaded:      # only after a failure
            if swap.read('brain') != swap.BUILT_IN:
                tidy('the built-in brain could come back', swap.to, swap.BUILT_IN)
            for brain in options.loaded:
                print(f'     rmmod {brain}:', swap.unload(brain) or 'done')

    hung = [thread.name for thread in threads[1:] if thread.is_alive()]
    check('no helper of this test died or hangs', not died and not hung, [*died, *hung] or '')

    def let_go():      # busy until virtax has dropped the last layer with something away
        try:
            control.put_away()
            return True
        except OSError:
            return False

    if os.path.exists(options.away):
        if waited(let_go, 60):
            os.remove(options.away)
        else:
            print(f'     {options.away} is still in use: {control.held()}')
    time.sleep(1)
    ended.set()
    follower.join(10)
    bad = [line for line in lines if trouble([line]) or MORE_TROUBLE.search(line)]
    check('Linux reports no trouble, and its log was followed to the end', not bad and not follower.is_alive() and
          not any(one.startswith('follow:') for one in died), bad[:5] or f'{len(lines)} lines')
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
