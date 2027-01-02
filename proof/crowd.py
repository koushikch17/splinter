"""Machines of a stock virtax that check their own memory, and what goes on around them in the tests of proof/.

It needs nothing of ours in virtax: copies are made with vx alone. All of it runs as root on the worker."""
import random
import subprocess
import threading
import time
from collections import Counter

import attached      # first: it sets where modules are looked for
from common import PROGRAM, counted, inside, monitors, whole
from splinter_mix import Failed, capture, disk_from, end, start_id, vx, waited
from test_catch import PAGE, content, fail, frame_at, frames
from test_repair import PATTERN, Shared

IMAGE = 'docker.io/library/busybox:1.37'
COPIES = 4
# It rests between two looks, so that the client is not measured against machines that take every processor.
CALM = PROGRAM.replace('\ndone', '\n  sleep 0.2\ndone')


def copy_of(point, name):
    """virtax's own copy of a point. splinter_mix.Copy asks for our changes in virtax, and a stock one has none."""
    boot = next(disk['disk'] for disk in vx('point', 'get', point)['disks'] if disk['name'] == 'boot')
    disk = vx('disk', 'copy', boot, '--name', name)['id']
    vx('disk', 'wait', disk)
    machine = vx('machine', 'create', disk, '--point', point, '--name', name)['id']
    vx('machine', 'wait', machine, 'running', wait=30)
    return machine


def start_of(machine, seconds=60):
    """start_id, asked again while the machine does not say: a busy server can take longer than one question waits. None when it never said."""
    until = time.monotonic() + seconds
    while not (found := start_id(machine, wait=20)) and time.monotonic() < until:
        time.sleep(1)
    return found


class Crowd:
    """One machine that compares 16 MiB again and again, and four copies of it."""
    def __init__(self, name='proof', program=CALM):
        known = set(monitors())
        self.first = vx('machine', 'create', disk_from(IMAGE, name), '--name', name, '--cpus', '1', '--memory', '256M', '--user', '0',
                        '--wait', '--', 'sh', '-c', program, wait=60)['id']
        if not waited(lambda: (counted(self.first) or (0,))[0] > 2, 40):
            raise Failed('the machine does not count')
        self.point = capture(self.first, name)
        self.machines = [self.first] + [copy_of(self.point, f'{name}-{which}') for which in range(COPIES)]
        if not all(waited(lambda: whole(each), 30) for each in self.machines):
            raise Failed('a copy has not the memory of the point')
        # virtax keeps a monitor ready with a small start of a machine in it. Ours have more mapped.
        self.monitors = {process for process, places in monitors().items() if process not in known and len(frames(process, places)) > 4096}
        if len(self.monitors) != COPIES + 1:
            raise Failed(f'{len(self.monitors)} monitors, not {COPIES + 1}')
        self.starts = [start_of(each) for each in self.machines]
        if None in self.starts:
            raise Failed(f'machine {self.starts.index(None)} does not say which start of Linux it is, so a new start could not be seen later')

    def counts(self):
        return [counted(each) for each in self.machines]

    def wrong(self, wait=90):
        """What is not right: each must go on, never have been wrong, be the same process, and its Linux never started anew."""
        before, found = [(each or (0, 0))[0] for each in self.counts()], []
        for which, each in enumerate(self.machines):
            if not waited(lambda: (counted(each) or (0,))[0] >= before[which] + 3, wait):
                found.append(f'machine {which} does not go on')
        for which, count in enumerate(self.counts()):
            if count is None or count[1]:
                found.append(f'machine {which}: {count}')
        if not all(whole(each) for each in self.machines):
            found.append('the 16 MiB are not what they were')
        if not self.monitors <= set(monitors()):
            found.append('a monitor is gone')
        for which, (each, old) in enumerate(zip(self.machines, self.starts)):
            new = start_of(each)
            if new is None:
                found.append(f'machine {which} does not say which start of Linux it is')
            elif new != old:
                found.append(f'machine {which}: its Linux started again ({old}, {new})')
        return found

    def shared(self, only=None):
        """Pages that all five have at one place from the same page of the server. `only`: the contents to choose from."""
        maps = {process: frames(process, places) for process, places in monitors().items() if process in self.monitors}
        one = min(maps.values(), key=len)
        often = Counter(frame for frame, _ in one.values())
        found = [Shared(at, frame, {process: each[at][1] for process, each in maps.items()}) for at, (frame, _) in sorted(one.items())
                 if often[frame] == 1 and all(at in each and each[at][0] == frame for each in maps.values())]
        return found if only is None else [page for page in found if next(iter(page.contents().values())) in only]

    def compared(self):
        """The contents of the 16 MiB that every machine compares and never writes."""
        data = subprocess.run(['vx', 'machine', 'exec', self.first, '--', 'cat', '/m/a'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60).stdout
        if len(data) != 16 << 20:
            raise Failed(f'{len(data)} bytes of the 16 MiB')
        return {data[at:at + PAGE] for at in range(0, len(data), PAGE)}

    def end(self):
        for each in self.machines:
            end(each)
        vx('point', 'remove', self.point)


class Busy(threading.Thread):
    """Copies start, are compared and end, and points of the first machine are taken and removed: virtax merges the layers they leave."""
    def __init__(self, crowd):
        super().__init__(daemon=True)
        self.crowd, self.stop, self.copies, self.points, self.bad = crowd, False, 0, 0, []
        self.start()

    def run(self):
        number = 0
        while not self.stop:
            number += 1
            try:
                copy = copy_of(self.crowd.point, f'busy-{number}')
                if not waited(lambda: whole(copy), 30):
                    self.bad.append(f'copy {number}: {inside(copy, "cat /m/count; md5sum </m/a; cat /m/want")}')
                end(copy)
                self.copies += 1
                vx('point', 'remove', capture(self.crowd.first, f'busy-{number}'))
                self.points += 1
            except (Failed, OSError, StopIteration) as failed:
                self.bad.append(f'{number}: {failed}')
                time.sleep(1)

    def ended(self):
        self.stop = True
        self.join(120)
        return not self.is_alive()


class Failing(threading.Thread):
    """Lets a shared page fail every `pause` seconds while `on()`, through Linux, and looks at it in all five machines afterwards.

    Each page that fails gets exactly one end, which Linux's answer and the module's account must agree on:
    rebuilt     a new page is in its place
    on_the_way  it was on its way to the put-away file, which had its content already
    no_spare    its layer had no spares yet, so it went to Linux
    lost        it had a spare and still could not be rebuilt
    left        anything else, or the two do not agree
    Only the first two are good."""
    ENDS = {'mended': 'rebuilt', 'on_the_way': 'on_the_way', 'no_spare': 'no_spare', 'pages_lost': 'lost'}
    GOOD = ('rebuilt', 'on_the_way')
    def __init__(self, crowd, pause=1.0):
        super().__init__(daemon=True)
        self.crowd, self.pause, self.stop, self.may = crowd, pause, False, threading.Lock()
        self.may.acquire()      # not before the repair is on
        self.failed = 0
        self.ends = dict.fromkeys((*self.ENDS.values(), 'left'), 0)
        self.skipped = self.none = self.right = self.own = 0
        self.wrong, self.pages, self.read = [], [], 0.0
        self.start()

    def on(self):
        self.may.release()

    def off(self):
        """Returns once no page is failing."""
        self.may.acquire()

    def run(self):
        while not self.stop:
            time.sleep(self.pause)
            with self.may:
                if self.stop:      # it is over, and our module may be gone
                    return
                try:
                    self.one()
                except Exception as error:      # a machine is refused a page, or has ended. Anything else is a fault of this test, and as bad
                    self.wrong.append(f'not readable: {error!r}')

    def bad(self):
        """How many had an end that is not good."""
        return sum(count for end, count in self.ends.items() if end not in self.GOOD)

    def told(self):
        return f'{self.failed} failed = ' + ' + '.join(f'{count} {end.replace("_", " ")}' for end, count in self.ends.items())

    def one(self):
        if not self.pages or time.monotonic() - self.read > 30:
            self.pages, self.read = self.crowd.shared(), time.monotonic()
        if not self.pages:      # all of it was just put away to disk. The machines ask for it again soon
            self.none += 1
            return
        page = random.choice(self.pages)
        was = page.contents()      # this also maps it, where the last repair took it away
        now = set(page.frames().values())
        if len(now) != 1 or len(set(was.values())) != 1 or not any(next(iter(was.values()))):
            self.pages.remove(page)      # somebody has written there since
            self.skipped += 1
            return
        lost, was = now.pop(), next(iter(was.values()))
        before = attached.account()
        answer = fail(lost)
        self.failed += 1
        grown = {name: count - before[name] for name, count in attached.account().items() if count != before[name]}
        grown.pop('failed', None)
        name = next(iter(grown)) if list(grown.values()) == [1] else ''
        end = self.ENDS.get(name, 'left')
        if (answer == 0) != (end in self.GOOD):
            end = 'left'
        self.ends[end] += 1
        if end not in self.GOOD:
            self.pages.remove(page)
            self.wrong.append(f'page {page.at:#x} is {end}: Linux said {answer}, the module counts {grown}')
            return
        have, now = page.contents(), page.frames()
        # The module says which page took its place. One that comes from the file is the one that several machines have now.
        new = attached.number('last_frame') if end == 'rebuilt' else Counter(now.values()).most_common(1)[0][0]
        for process in now:
            if PATTERN in have[process] or now[process] == lost:
                self.wrong.append(f'page {page.at:#x} in {process}')
            elif now[process] != new:
                self.own += 1      # the machine has written there meanwhile
            elif have[process] == was:
                self.right += 1
            else:
                self.wrong.append(f'page {page.at:#x} in {process} holds something else')

    def ended(self):
        """Call it while it is off."""
        self.stop = True
        self.may.release()
        self.join(30)
        return not self.is_alive()


def byte_changed(crowd, which):
    """Changes one byte of the 16 MiB in the memory of one machine, from outside, as a fault of ours would. Gives back its place.

    Only a page that all five still have from the point will do: the machine's second copy of the 16 MiB holds the same bytes,
    but is written anew in each look, and a byte changed there is gone before anybody compares it."""
    process, pages = sorted(crowd.monitors)[which], crowd.shared(crowd.compared())
    if not pages:
        raise Failed('no page of the 16 MiB found')
    page = pages[len(pages) // 2]
    address = frames(process, monitors()[process])[page.at][1]
    was = content(process, address)
    with open(f'/proc/{process}/mem', 'r+b', buffering=0) as memory:
        memory.seek(address + 100)
        memory.write(bytes([was[100] ^ 1]))
    now = content(process, address)
    if sum(a != b for a, b in zip(was, now)) != 1:
        raise Failed('the byte was not changed')
    return page.at + 100


__all__ = ['Crowd', 'Busy', 'Failing', 'byte_changed', 'copy_of', 'frame_at']
