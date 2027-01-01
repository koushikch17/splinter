#!/usr/bin/env python3
"""A second page is broken, and nobody knows it until the repair reads it. The server must go on, and nobody gets wrong data.

Linux takes a page out of its own map (`hide`), so a read of it in the kernel faults, as one of a broken page does. It is
a page fault and no machine check, as no chip is broken. Machines have their own map and could still read the page.

With --plain the repair reads in the ordinary way, as it did before. Linux must then report a crash, which shows that the
test can fail. The server is of no use after that.

usage: sudo python3 module/repair/test_reads.py [--times 20 | --plain]     (after build.sh and load.sh)"""
import argparse
import os
import subprocess
import sys

from test_layers import NAMES, Machines, check, failures, held, settled, shared, trouble, write_file
from common import counted, inside, kernel_says, make, whole
from splinter_mix import capture, start_id, waited
from test_catch import PAGE, content, fail, poisoned
from test_repair import number, told
from test_refuses import by_group, seen

NAME = NAMES[0]


class Hidden:
    """A page frame that Linux itself cannot read for a while."""
    def __init__(self, frame):
        self.frame = frame

    def __enter__(self):
        told('hide', self.frame)

    def __exit__(self, *_):
        told('unhide', self.frame)


def both_refused(failed, other):
    """`failed` fails while `other`, of the same group, cannot be read: neither is rebuilt, and nobody is given them."""
    unread, refused = number('unread'), number('pages_lost')
    with Hidden(other.frame):
        answer = fail(failed.frame)
        # Linux is told of the other one too, and comes with it a little later.
        later = waited(lambda: number('pages_lost') == refused + 2, 5)
    good = answer != 0 and later and number('unread') == unread + 1 and poisoned(failed.frame) and poisoned(other.frame)
    return (good and seen(failed) == seen(other) == {None}) or print(
        f'     answer {answer}, {number("unread") - unread} not read, {number("pages_lost") - refused} refused, {len(seen(failed))} and {len(seen(other))} contents')


def spare_unreadable(first, second):
    """The group's spare cannot be read when the second page fails."""
    if fail(first.frame) != 0:
        return print('     the first page was not rebuilt')
    unread, spare = number('unread'), number('last_spare')
    with Hidden(spare):
        answer = fail(second.frame)
        later = waited(lambda: poisoned(spare), 5)
    return answer != 0 and later and number('unread') == unread + 1 and seen(second) == {None} or print(
        f'     answer {answer}, the spare was marked: {later}, {number("unread") - unread} not read')


def written_to(machines, page):
    """A machine writes to a page that cannot be read, so the kernel copies it for that machine. The others must go on with a new one."""
    data = subprocess.run(['vx', 'machine', 'exec', machines.first, '--', 'cat', f'/m/{NAME}'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60).stdout
    was, mended, writer = next(iter(page.contents().values())), number('mended'), machines.with_file(NAME)[-1]
    at = next(at for at in range(0, len(data), PAGE) if data[at:at + PAGE] == was)
    with Hidden(page.frame):
        said = inside(writer, f'printf x | dd of=/m/{NAME} bs=1 seek={at} conv=notrunc 2>/dev/null; echo through')
        check('the page is rebuilt for the others', waited(lambda: number('mended') == mended + 1, 5), number('mended') - mended)
    print(f'     the one that wrote says {said} and {"runs" if counted(writer) else "has ended"}')
    after = [content(process, address) for process, address in page.places.items() if process != machines.process[writer]]
    check('and they have it', len(after) == len(machines.with_file(NAME)) - 1 and set(after) == {was})
    return writer


def spares_made(page):
    """Spares are made while a page of the layer cannot be read: its group gets none, and all others do."""
    with Hidden(page.frame):
        told('protect', 1)
        check('the spares are made', settled())
    return number('data_pages')


def run(machines, times):
    began = {each: start_id(each) for each in machines.has}
    check('every layer has its spares', settled())
    groups = by_group(shared(machines, NAME))
    check('there are enough groups', len(groups) >= 2 * times + 2, len(groups))
    if failures:
        return
    writer = written_to(machines, groups[2 * times][0])      # first, as it has a machine read the whole file
    good = [both_refused(*pages[:2]) for pages in groups[:times]]
    check(f'{times} times a neighbour could not be read: the server goes on, and nobody is given either page', all(good), good.count(True))
    good = [spare_unreadable(*pages[:2]) for pages in groups[times:2 * times]]
    check(f'{times} times the spare could not be read: the server goes on, and nobody is given the page', all(good), good.count(True))

    told('protect', 0)
    check('the spares go', waited(lambda: number('layers') == 0, 10))
    told('protect', 1)
    settled()
    covered, unread = number('data_pages'), number('unread')
    told('protect', 0)
    less = covered - spares_made(groups[2 * times + 1][0])
    check('a page that cannot be read while spares are made leaves only its group without one', 0 < less <= 16 and number('unread') == unread + 1, less)

    mended, pages = number('mended'), [pages[-1] for pages in groups[2 * times + 2:2 * times + 2 + times]]
    check('after all that pages are still rebuilt', all(fail(page.frame) == 0 for page in pages) and number('mended') == mended + len(pages) > mended, len(pages))
    others = [each for each in machines.has if each != writer]
    counts = {each: counted(each) for each in others}
    check('the other machines run on and find nothing wrong', all(waited(lambda: (counted(each) or (0,))[0] >= count[0] + 3, 60) and counted(each)[1] == 0
                                                                  for each, count in counts.items()) and all(whole(each) for each in others))
    check('none was started again', all(start_id(each) == began[each] for each in others))


def plain(machines):
    """The same with an ordinary read. What Linux says of it."""
    settled()
    failed, other = by_group(shared(machines, NAME))[0][:2]
    told('harm', 3)
    told('hide', other.frame)
    said = len(kernel_says())
    order = f'open("/sys/devices/system/memory/hard_offline_page", "w").write("{failed.frame * PAGE:#x}")'
    try:
        subprocess.run([sys.executable, '-c', order], timeout=20, capture_output=True)
    except subprocess.TimeoutExpired:
        pass
    lines = [line for line in kernel_says()[said:] if 'BUG:' in line or 'RIP: 0010' in line]
    check('with an ordinary read Linux reports a crash in the kernel', any('BUG: unable to handle page fault' in line for line in lines), lines[:2])
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', flush=True)
    os._exit(bool(failures))      # the crash took the module's lock with it, so nothing can be cleaned up


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--times', type=int, default=20)
    options.add_argument('--plain', action='store_true')
    options = options.parse_args()
    machines, said = Machines(), len(kernel_says())
    check('the processor can read a broken page safely, and failures are heard of', number('hooked') == 1)
    settled()
    before = held()
    try:
        machines.first = machines.added(lambda: make('reads'), NAMES[:1])
        write_file(machines.first, NAME)
        machines.points.append(capture(machines.first, 'reads'))
        for which in range(3):
            machines.copy(0, f'reads-{which}', NAMES[:1])
        if options.plain and not failures:
            plain(machines)
        if not failures:
            run(machines, options.times)
    finally:
        told('protect', 1)
        machines.end()
    check('nothing is left of the spares', waited(lambda: held() == before, 30), f'{before} before and {held()} now')
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'{len(failures)} failed: {failures}' if failures else 'all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
