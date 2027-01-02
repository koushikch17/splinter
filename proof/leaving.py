#!/usr/bin/env python3
"""Pages that fail on their way to disk: virtax has taken them out of their layer, and the put-away file has not got them yet.

On a quick disk that takes a moment, and no other test ever met it. Here the disk under the put-away file is slow: Linux's own
`delay` target writes late and reads at once. Each failed page is overwritten (spoil), so nobody can be right by reading the old one.

usage: proof/run.sh proof/leaving.py FOLDER [--rounds 2]     (after the attach module and brains.py)

back      the disk takes nothing, pages fail on their way to it, and the repair is switched off at that moment. That must wait until the
          disk has them, and then virtax's own code answers. In every second round attach.py does all of it
waitless  the same with a module that leaves the wait out. Somebody must read a wrong byte
held      the disk takes nothing for longer than the repair waits. The order to switch it off must be refused (EBUSY), the repair stays on, and
          nobody reads a wrong byte. Once the disk is free it goes off
slow      every write comes three seconds late, memory is put away again and again, the machines run, and pages fail meanwhile

The disk, the put-away and the machines are real. The failures are simulated. For `back`, `waitless` and `held` the machines' processes are
stopped for a few seconds, so that what is put away is what the test asks for; they run on before the repair is off."""
import argparse
import errno
import glob
import os
import random
import signal
import subprocess
import sys
import threading
import time
import traceback
from array import array
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import attached
import brains
import swap
from common import check, failures, kernel_says, monitors, trouble
from crowd import Crowd
from splinter_mix import waited
from test_catch import PAGE, content, fail, frames
from test_repair import PATTERN
from test_swap import Control, total

NAME = 'proof-leaving'
IMAGE, PLACE = f'/var/tmp/{NAME}.img', f'/mnt/{NAME}'
AWAY = f'{PLACE}/away'
LATE = 3000           # ms that a write takes in `slow`
WAIT = 10             # s that the repair waits for the disk when it is switched off, as ON_THE_WAY_MS in module/attach/attach.h
STAYS = 'virtax_attach: the disk does not take a page that failed on its way there. The repair stays on'
NEVER = 600_000       # ms: so late that it only comes when the test lets it
TURNS = 5             # at most, until some of our pages are on their way
TIGHT = 8 << 20       # with this limit virtax puts away all that nobody asks for
brains.ODD['waitless'] = ('c/attach.h', r'^\t\twaits = marked_on_the_way\(\);', '\t\twaits = marked_on_the_way() && false;')


def run(*command):
    ran = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if ran.returncode:
        raise SystemExit(f'leaving: {" ".join(command)}: {ran.stderr.strip()}')
    return ran.stdout.strip()


class Disk:
    """A file system on a disk whose writes come as late as we say. Reads come at once. It has no journal, which would wait for itself."""
    def __init__(self, mib=768):
        run('modprobe', 'dm-delay')
        with open(IMAGE, 'wb') as file:
            os.posix_fallocate(file.fileno(), 0, (mib + 128) << 20)
        self.under = run('losetup', '--find', '--show', IMAGE)
        self.sectors = run('blockdev', '--getsz', self.under)
        run('dmsetup', 'create', NAME, '--table', self.table(0))
        run('mkfs.ext4', '-q', '-O', '^has_journal', '-E', 'lazy_itable_init=0', f'/dev/mapper/{NAME}')
        os.makedirs(PLACE, exist_ok=True)
        run('mount', f'/dev/mapper/{NAME}', PLACE)
        run('dd', 'if=/dev/zero', f'of={AWAY}', 'bs=1M', f'count={mib}', 'conv=fsync')

    def table(self, late):
        return f'0 {self.sectors} delay {self.under} 0 0 {self.under} 0 {late}'

    def late(self, ms):
        """From now on. What waited until now is written at once."""
        run('dmsetup', 'reload', NAME, '--table', self.table(ms))
        run('dmsetup', 'resume', '--nolockfs', NAME)      # else ext4 writes its first block now and waits for it

    def end(self):
        run('umount', PLACE)
        run('dmsetup', 'remove', '--retry', NAME)
        run('losetup', '-d', self.under)
        os.remove(IMAGE)


class Watch:
    """The 16 MiB that all machines compare and never write: where they are in each monitor, and what they hold."""
    def __init__(self, crowd):
        self.crowd = crowd
        self.pages = crowd.shared(crowd.compared())
        self.was = [next(iter(page.contents().values())) for page in self.pages]
        self.pool = ThreadPoolExecutor(len(crowd.monitors))
        self.maps = []
        for process in sorted(crowd.monitors):
            numbers = [page.places[process] // PAGE for page in self.pages]
            first = min(numbers)
            self.maps.append((os.open(f'/proc/{process}/pagemap', os.O_RDONLY), first * 8, (max(numbers) - first + 1) * 8, [number - first for number in numbers]))

    def frames(self):
        """For each page its frame in each monitor, 0 where it is not mapped now."""
        columns = []
        for file, at, size, numbers in self.maps:
            entries = array('Q', os.pread(file, size, at))
            columns.append([entries[number] & ((1 << 55) - 1) if entries[number] >> 63 else 0 for number in numbers])
        return list(zip(*columns))

    def read(self, which):
        """Reads these pages in all monitors at once. What is wrong, and how many of the pages it read hold the pattern of a failed one."""
        def one(process):
            return [(number, process, content(process, self.pages[number].places[process])) for number in which]
        found = [each for part in self.pool.map(one, sorted(self.crowd.monitors)) for each in part]
        wrong = [f'page {self.pages[number].at:#x} in {process}' for number, process, held in found if held != self.was[number]]
        return wrong, sum(held.startswith(PATTERN) for _, _, held in found)

    def end(self):
        self.pool.shutdown()
        for file, *_ in self.maps:
            os.close(file)


def failed(frame):
    """Lets a page fail. The one end the module counts for it, or what else there is to say."""
    before = attached.account()
    answer = fail(frame)
    grown = {name: count - before[name] for name, count in attached.account().items() if count != before[name]}
    grown.pop('failed', None)
    name = next(iter(grown)) if list(grown.values()) == [1] else f'{grown}'
    return name if answer == 0 else f'{name}, Linux said {answer}'


def slow(crowd, watch, disk, control, seconds=300):
    """Until the first round in which a page failed on its way, for `seconds` at most.

    virtax only puts away while more is in memory than the limit. Under a limit that stays, it does so for a moment, and then what the machines
    use fits and it rests for good. So each round first lets them have all they ask for, and then sets the limit to half of what is there.

    Somebody had the page a moment ago and now nobody has: virtax asks who still needs it, and puts it away half a second later, or sooner
    when room is short. Written it is three seconds after that at the earliest. So until then the page is in its layer or on its way, and it is
    still virtax's."""
    disk.late(LATE)
    ends, wrong, looks, rounds = Counter(), [], 0, 0
    until = time.monotonic() + seconds
    while time.monotonic() < until and not ends['on_the_way'] and not wrong:
        rounds += 1
        control.put_away(AWAY)
        time.sleep(2.5)
        there, turns, before = control.held(), away_turns(), ends.copy()
        control.put_away(AWAY, there['in_memory'] // 2)
        seen, began = {}, time.monotonic()
        while time.monotonic() - began < 2:
            at = time.monotonic()
            for number, mapped in enumerate(watch.frames()):
                have = set(mapped) - {0}
                if len(have) == 1:
                    seen[number] = (at, *have)
                elif have:
                    seen.pop(number, None)
            time.sleep(0.05)
        last_look = at
        free = [number for number, (last, _) in seen.items() if last_look - last > 0.5]
        done = []
        for number in random.sample(free, min(len(free), 64)):      # those put away lie side by side, so the first ones would not do
            last, frame = seen[number]
            if time.monotonic() - last < LATE / 1000 - 0.1:      # later it may be written, and the page somebody else's
                ends[failed(frame)] += 1
                done.append(number)
        control.put_away(AWAY)      # under the limit who reads waits for room, and that waits for the disk
        more, _ = watch.read(done)
        wrong += more
        looks += len(done) * len(crowd.monitors)
        print(f'     round {rounds}: {there["in_memory"] >> 20} MiB in memory, limit {there["in_memory"] >> 21}; virtax put away in {away_turns() - turns} turns; '
              f'{len(free)} of our pages with nobody; failed: {dict(ends - before)}', flush=True)
    control.put_away(AWAY)
    disk.late(0)
    print('     slow:', dict(ends), f'{looks} looks right after, {rounds} rounds', flush=True)
    check('PAGES FAILED ON THEIR WAY TO THE DISK', ends['on_the_way'] > 0, dict(ends))
    check('every failed page was rebuilt or on its way', set(ends) <= {'mended', 'on_the_way'}, dict(ends))
    check('each was right in every machine right afterwards', looks and not wrong, wrong[:5])
    check('the machines go on', not (bad := crowd.wrong()), bad)
    attached.off()


def away_turns():
    """How often virtax's own thread was called to put memory away, in our code."""
    return swap.calls()[attached.BUILT_IN]['away_work']


def fail_leaving(crowd, watch, disk, control, many=64):
    """Fails pages while the disk takes nothing. The numbers of those that were on their way. The machines stand still afterwards."""
    ours = {process: {page.places[process] for page in watch.pages} for process in crowd.monitors}
    others = [(process, [at for _, at in frames(process, monitors()[process]).values() if at not in ours[process]]) for process in sorted(crowd.monitors)]
    for process in crowd.monitors:
        os.kill(process, signal.SIGSTOP)
    told = Counter()
    for turn in range(TURNS):
        control.put_away(AWAY, TIGHT)
        low = waited(lambda: control.held()['in_memory'] < 1 << 20, 15)
        control.put_away(AWAY)
        watch.read(range(len(watch.pages)))      # so these are in memory and nearly nothing else is
        before = watch.frames()
        held = control.held()
        disk.late(NEVER)
        control.put_away(AWAY, TIGHT)
        time.sleep(1.2)      # virtax's thread asks who needs them, and then waits for the disk with what it has put away by then
        # Who needs room now makes it: that puts away up to 1024 pages more, and then waits for room as well. It gets it once the limit is gone.
        for process, places in others:
            threading.Thread(target=content, args=(process, places[len(places) // 2]), daemon=True).start()
        time.sleep(0.8)
        there = [number for number, mapped in enumerate(before) if len(set(mapped)) == 1 and mapped[0]]
        picked = there[::max(1, len(there) // many)]
        ends = {number: failed(before[number][0]) for number in picked}
        now = Counter(ends.values())
        told += now
        print(f'     {held["in_memory"] >> 20} MiB in memory (all else away: {bool(low)}), {len(there)} of {len(watch.pages)} pages there, then the disk took nothing. Failed: {dict(now)}', flush=True)
        if told['on_the_way']:
            break
        # virtax goes round all memory and puts away 1024 pages or a few more before it waits for the disk. They were all somebody else's.
        # Next time it begins where it stopped.
        if turn + 1 < TURNS:
            control.put_away(AWAY)
            disk.late(0)
            time.sleep(1)
    check('pages failed on their way to a disk that takes nothing', told['on_the_way'] > 0, dict(told))
    check('every other one was rebuilt', set(told) <= {'mended', 'on_the_way'}, dict(told))
    return [number for number, end in ends.items() if end == 'on_the_way']


def go_on(crowd):
    for process in crowd.monitors:
        try:
            os.kill(process, signal.SIGCONT)
        except ProcessLookupError:
            pass


def waits_inside():
    """Whether some task is in the module's switch of the repair now."""
    for file in glob.glob('/proc/[0-9]*/task/*/stack'):
        try:
            with open(file) as stack:
                if 'arm_set' in stack.read():
                    return True
        except OSError:
            pass
    return False


def arm_off():
    """Asks once. After a refusal swap.write() asks a second time, as Python writes again what it could not write when it closes the file."""
    file = os.open(f'{swap.PLACE}/arm', os.O_WRONLY)
    try:
        os.write(file, b'0')
    finally:
        os.close(file)


class Order(threading.Thread):
    """Switches the repair off, or gives all back with attach.py, and notes when that was done."""
    def __init__(self, tool):
        super().__init__(daemon=True)
        self.tool, self.began, self.ended, self.error = tool, time.monotonic(), None, None
        self.start()

    def run(self):
        try:
            attached.off() if self.tool else arm_off()
        except (OSError, attached.Refused) as error:
            self.error = error
        self.ended = time.monotonic()


def back(crowd, watch, disk, control, tool):
    what = 'attach.py off' if tool else 'arm=0'
    going = fail_leaving(crowd, watch, disk, control)
    order = Order(tool)
    inside = waited(waits_inside, 5)
    control.put_away(AWAY)      # no limit, so that who asks gets room
    began = time.monotonic()
    wrong, _ = watch.read(going[::2])      # the machines stand still, so these are the first who ask
    disk_waits = order.ended is None
    print(f'     {len(going[::2])} pages read in all machines in {time.monotonic() - began:.2f} s while the disk had none of them', flush=True)
    go_on(crowd)
    time.sleep(3)
    early = order.ended is None and bool(waits_inside())
    released = time.monotonic()
    disk.late(0)
    order.join(150)
    after, _ = watch.read(going)
    check(f'{what} WAITED UNTIL THE DISK HAD THEM', inside and disk_waits and early and order.ended and not order.error,
          f'{released - order.began:.1f} s while the disk took nothing, and {(order.ended or 0) - released:.2f} s after that {order.error or ""}')
    if not tool:
        attached.off()
    check('nobody read a wrong byte while it waited', not wrong, wrong[:5])
    check('nor once the repair was off', not after, after[:5])
    later, _ = watch.read(range(len(watch.pages)))
    check("nor from virtax's own code: all of the 16 MiB", not later and not attached.loaded(), later[:5])
    check('the machines go on', not (bad := crowd.wrong()), bad)


def held(crowd, watch, disk, control):
    going = fail_leaving(crowd, watch, disk, control)
    order = Order(False)
    inside = waited(waits_inside, 5)
    control.put_away(AWAY)      # no limit, so that who asks gets room
    wrong, _ = watch.read(going[::2])
    go_on(crowd)
    order.join(WAIT + 20)
    took = (order.ended or time.monotonic()) - order.began
    check('THE DISK TOOK NOTHING FOR OVER 10 S: arm=0 IS REFUSED', inside and order.ended and WAIT <= took < WAIT + 5 and getattr(order.error, 'errno', None) == errno.EBUSY,
          f'{took:.1f} s, {order.error or "no error"}')
    check('the repair stays on', swap.read('arm') == 'Y' and attached.number('hooked') == 1, f'arm {swap.read("arm")}, hooked {swap.read("hooked")}')
    more, _ = watch.read(going)      # still not on the disk
    check('nobody read a wrong byte while the disk took nothing', going and not wrong + more, (wrong + more)[:5])
    now = watch.frames()
    other = next((number for number, mapped in enumerate(now) if number not in going and len(set(mapped)) == 1 and mapped[0]), None)
    end = None if other is None else failed(now[other][0])
    more, _ = watch.read([] if other is None else [other])
    check('and it still works: one more page failed, was rebuilt and is right', end == 'mended' and not more, f'{end} {more[:5]}')
    said = [line for line in kernel_says() if STAYS in line]
    check('Linux was told once why', len(said) == 1, said)
    disk.late(0)
    order = Order(False)
    order.join(WAIT + 20)
    check('once the disk is free the repair goes off', order.ended and not order.error and swap.read('arm') == 'N', f'{(order.ended or 0) - order.began:.2f} s {order.error or ""}')
    after, _ = watch.read(range(len(watch.pages)))
    check('nobody reads a wrong byte then', not after, after[:5])
    attached.off()
    later, _ = watch.read(range(len(watch.pages)))
    check("nor from virtax's own code: all of the 16 MiB", not later and not attached.loaded(), later[:5])
    check('the machines go on', not (bad := crowd.wrong()), bad)


def waitless(folder, crowd, watch, disk, control):
    attached.insmod(f'{folder}/waitless/{attached.NAME}.ko')
    attached.patched()
    attached.on()
    swap.write('spoil', 1)
    going = fail_leaving(crowd, watch, disk, control)
    order = Order(False)
    order.join(5)
    check('without the wait the repair is off at once, and the disk has nothing yet', order.ended and not order.error, f'{(order.ended or 0) - order.began:.2f} s {order.error or ""}')
    control.put_away(AWAY)
    wrong, pattern = watch.read(going)
    check('WITHOUT THE WAIT WRONG BYTES ARE READ', bool(wrong), f'{len(wrong)} of {len(going) * len(crowd.monitors)} looks wrong, {pattern} of them the pattern of a failed page')
    go_on(crowd)
    disk.late(0)
    found = waited(lambda: any(count and count[1] for count in crowd.counts()), 60)
    check('and the machines find them too', bool(found), f'(looks, wrong): {crowd.counts()}')
    attached.off()


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1].split('\n')[0])
    options.add_argument('folder')
    options.add_argument('--rounds', type=int, default=2)
    options.add_argument('--only', choices=['slow'], help='leaves the other parts out')
    options = options.parse_args()
    folder, said = os.path.abspath(options.folder), len(kernel_says())
    attached.build()
    if not options.only:
        brains.odd_module('waitless', folder)
    disk, control, crowd = Disk(), Control(), Crowd()
    try:
        watch = Watch(crowd)
        print(f'     {len(watch.pages)} pages of the 16 MiB are shared by all', flush=True)
        for number in range(0 if options.only else options.rounds):
            attached.on()
            swap.write('spoil', 1)
            back(crowd, watch, disk, control, tool=number % 2 == 1)
            if failures:
                break
        if not failures and not options.only:
            waitless(folder, crowd, watch, disk, control)
            watch.end()
            if not failures:      # those machines have read wrong bytes, so others take their place
                crowd.end()
                crowd = Crowd('proof-again')
                watch = Watch(crowd)
        if not failures:
            for part in (slow,) if options.only else (held, slow):      # `slow` is last, as it needs luck
                if not failures:
                    attached.on()
                    swap.write('spoil', 1)
                    part(crowd, watch, disk, control)
            watch.end()
    except BaseException:
        check('the test came to its end', False, traceback.format_exc())
    finally:
        go_on(crowd)
        disk.late(0)
    if not failures:
        crowd.end()

        def let_go():
            try:
                control.put_away()
                return True
            except Exception:      # busy until the last layer with something on the disk is gone
                return False
        check('the file for memory can go', waited(let_go, 60))
        disk.end()
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'leaving: {len(failures)} failed: {failures}' if failures else 'leaving: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
