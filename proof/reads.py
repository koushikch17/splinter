#!/usr/bin/env python3
"""While a stock virtax_host is taken over, a second page is broken and nobody knows it until the kernel reads it. The server must go on.

Linux takes a page out of its own map (`hide`), so a read of it in the kernel faults, much as one of a broken page does. It is
a page fault and no machine check, as no chip is broken. Machines have their own map and could still read the page.

1. A machine writes to such a page while right code is on trial. The machine may end. The trial must go on, and the others get the page back
2. A page fails while a neighbour that it is rebuilt from cannot be read
3. A page fails while its spare cannot be read
4. After that pages are still rebuilt, no other machine noticed, and the module is given back

--plain reads in the ordinary way, as before. Linux must then report a crash, or the test proves nothing. The server is of no use after it.

usage: proof/run.sh proof/reads.py FOLDER [--times 20 | --plain]     (after the attach module and brains.py)"""
import argparse
import os
import subprocess
import sys

import attached
import swap
from crowd import CALM, Crowd, copy_of
from common import check, failures, inside, kernel_says, trouble
from splinter_mix import end, waited
from test_catch import PAGE, content, fail, poisoned
from test_repair import group

# 8 MiB that no machine reads until we ask for it, beside the 16 MiB that all compare.
STILL = CALM.replace('md5sum </m/a >/m/want;', 'dd if=/dev/urandom of=/m/still bs=1M count=8 2>/dev/null; md5sum </m/a >/m/want;', 1)


class Hidden:
    """A page frame that Linux itself cannot read for a while."""
    def __init__(self, frame):
        self.frame = frame

    def __enter__(self):
        swap.write('hide', self.frame)

    def __exit__(self, *_):
        swap.write('unhide', self.frame)


def seen(page):
    """What the monitors get there: the content, or None when Linux refuses it."""
    found = set()
    for process, address in page.places.items():
        try:
            found.add(content(process, address))
        except OSError:
            found.add(None)
    return found


def still_pages(crowd):
    data = subprocess.run(['vx', 'machine', 'exec', crowd.first, '--', 'cat', '/m/still'], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=60).stdout
    for each in crowd.machines:      # each reads them once, so that they are mapped everywhere. cat would hand them on unread
        inside(each, 'md5sum </m/still', 60)
    places = {data[at:at + PAGE]: at for at in range(0, len(data), PAGE)}
    groups = {}
    for page in crowd.shared(places):
        groups.setdefault(group(page.at // PAGE), []).append(page)
    return places, [pages for pages in groups.values() if len(pages) >= 3]


def lost(failed, hidden, all_of_them):
    """`failed` fails while `hidden` cannot be read. Nothing is rebuilt from it, and nobody is given a page that is lost."""
    unread, refused = attached.number('unread'), attached.number('pages_lost')
    with Hidden(hidden):
        answer = fail(failed.frame)
        later = waited(lambda: poisoned(hidden), 5)      # Linux is told of that one too
    good = answer != 0 and later and attached.number('unread') == unread + 1 and attached.number('pages_lost') > refused and poisoned(failed.frame)
    return good and all(seen(page) == {None} for page in all_of_them) or print(
        f'     answer {answer}, the other was marked: {later}, {attached.number("unread") - unread} not read, {attached.number("pages_lost") - refused} lost')


def written_to(folder, crowd, page, at):
    """A copy more writes to a page that cannot be read, while right code is on trial."""
    writer, was = copy_of(crowd.point, 'reads-writer'), next(iter(page.contents().values()))
    try:
        attached.insmod(f'{folder}/a/virtax_brain_a.ko')
        check('right code is on trial', attached.to('virtax_brain_a', trial=30000) == 'trial', swap.read('state'))
        mended, wrong = attached.number('mended'), attached.number('pages_wrong')
        with Hidden(page.frame):
            said = inside(writer, f'printf x | dd of=/m/still bs=1 seek={at} conv=notrunc 2>/dev/null; echo through')
            check('the page that a machine wrote to is rebuilt for the others', waited(lambda: attached.number('mended') == mended + 1, 5), attached.number('mended') - mended)
        print(f'     the one that wrote says {said}')
        check('they have it', seen(page) == {was})
        check('and the trial of right code goes on', swap.read('state') == 'trial' and attached.number('pages_wrong') == wrong, f'{swap.read("state")}, {swap.read("wrong")}')
        check('the code is kept', swap.confirm() == 'done' and swap.read('brain') == 'virtax_brain_a', swap.read('last'))
        check('ours answers again', attached.to(attached.BUILT_IN) == 'done')
    finally:
        end(writer)


def run(folder, crowd, times):
    places, groups = still_pages(crowd)
    check('there are enough groups', len(groups) > 2 * times, len(groups))
    if failures:
        return
    first = groups.pop()[0]
    written_to(folder, crowd, first, places[next(iter(first.contents().values()))])
    good = [lost(one, two.frame, (one, two)) for one, two, *_ in groups[:times]]
    check(f'{times} times a neighbour could not be read: the server goes on, and nobody is given either page', all(good), good.count(True))
    good = []
    for one, two, *_ in groups[times:2 * times]:
        was = next(iter(one.contents().values()))
        good.append(fail(one.frame) == 0 and seen(one) == {was} and lost(two, attached.number('last_spare'), (two,)))
    check(f'{times} times the spare could not be read: the server goes on, and nobody is given the page', all(good), good.count(True))
    compared = crowd.shared(crowd.compared())[:times]
    check('after that pages are still rebuilt', len(compared) == times and all(fail(page.frame) == 0 for page in compared), len(compared))
    wrong = crowd.wrong()
    check('no machine noticed anything', not wrong, wrong)


def plain(crowd):
    groups = still_pages(crowd)[1]
    check('there are groups', len(groups) > 0, len(groups))
    one, two = groups[0][:2]
    swap.write('harm', 3)
    swap.write('hide', two.frame)
    said = len(kernel_says())
    order = f'open("/sys/devices/system/memory/hard_offline_page", "w").write("{one.frame * PAGE:#x}")'
    try:
        subprocess.run([sys.executable, '-c', order], timeout=20, capture_output=True)
    except subprocess.TimeoutExpired:
        pass
    lines = [line for line in kernel_says()[said:] if 'BUG:' in line or 'RIP: 0010' in line]
    check('WITH AN ORDINARY READ LINUX REPORTS A CRASH IN THE KERNEL', any('BUG: unable to handle page fault' in line for line in lines), lines[:2])
    print(f'reads: {len(failures)} checks failed' if failures else 'reads: all right', flush=True)
    os._exit(bool(failures))      # the crash took the module's lock with it, so nothing can be cleaned up


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--times', type=int, default=20)
    options.add_argument('--plain', action='store_true')
    options = options.parse_args()
    folder, said = os.path.abspath(options.folder), len(kernel_says())
    crowd = Crowd('reads', STILL)
    try:
        attached.on(folder)
        check('failures are heard of, and the processor can read a broken page safely', attached.number('hooked') == 1)
        if options.plain:
            plain(crowd)
        run(folder, crowd, options.times)
    finally:
        crowd.end()
    check('it is given back', attached.off() > 0 and not attached.loaded())
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    print(f'reads: {len(failures)} checks failed' if failures else 'reads: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
