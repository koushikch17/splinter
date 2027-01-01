#!/usr/bin/env python3
"""One page of memory fails under five running machines: first without the protection, then with it.

The failure is simulated. Linux is told that the page failed, as it is when a chip reports it. Without the protection the
page also becomes unreadable, as in a broken chip: whoever reads it is ended. With it, the page is overwritten before it is
rebuilt, so that a repair which used the old content would be seen.

It ends with an error when something does not go as it says.

usage: proof/run.sh module/repair/demo.py [--more 100]     (after build.sh and load.sh)"""
import argparse
import sys
import time

from status import lines, status
if status() is None:
    sys.exit('demo: the module with the repair is not loaded. Run build.sh and load.sh first')
from test_layers import check, failures, settled
from common import counted, kernel_says, make, monitors, trouble, whole
from splinter_mix import Copy, capture, end, start_id, vx, waited
from test_catch import fail, frames
from test_repair import file_pages, number, shared_pages, spread, told

COPIES = 4


def say(text=''):
    print(text, flush=True)


class Five:
    """A machine and four copies of it. Each reads the same 16 MiB over and over and compares them."""
    def __init__(self, name):
        self.name, self.copies, self.first, self.point, self.known = name, [], None, None, set(monitors())

    def __enter__(self):
        try:
            self.first = make(f'demo-{self.name}')
            self.point = capture(self.first, f'demo-{self.name}')
            for which in range(COPIES):
                copy = Copy(self.point, f'demo-{self.name}-{which + 1}')
                self.copies.append(copy)
                check(f'copy {which + 1} runs', copy.running, copy.why) if not copy.running else None
        except BaseException:
            self.__exit__()
            raise
        self.machines = [self.first, *(copy.id for copy in self.copies)]
        self.began = self.starts()
        return self

    def __exit__(self, *_):
        for copy in self.copies:
            copy.end()
        if self.first:
            end(self.first)
        if self.point:
            vx('point', 'remove', self.point)

    def starts(self):
        return [start_id(each) for each in self.machines]

    def pages(self):
        """Pages of the 16 MiB that all five have from one and the same page of the server."""
        mine = {process: places for process, places in monitors().items() if process not in self.known and len(frames(process, places)) > 2000}
        content = file_pages(self.first)
        return [page for page in shared_pages(mine) if next(iter(page.contents().values())) in content]

    def running(self):
        return [each for each in self.machines if counted(each)]

    def check_on(self):
        """Whether all five go on for three more rounds, have found nothing wrong, and were never started again."""
        before = {each: counted(each) or (0, 0) for each in self.machines}
        on = all(waited(lambda: (counted(each) or (0,))[0] >= count[0] + 3, 30) for each, count in before.items())
        return on and all((counted(each) or (0, 1))[1] == 0 and whole(each) for each in self.machines) and self.starts() == self.began


def without():
    say('\n1. WITHOUT THE PROTECTION')
    told('protect', 0)
    check('the protection is off', not status()['protect'] and number('layers') == 0)
    with Five('off') as five:
        pages = five.pages()
        check('five machines run, and share pages of memory', len(five.running()) == 5 and bool(pages), f'{len(pages)} pages of 4 KiB')
        if failures:
            return
        told('unreadable', 1)
        said = len(kernel_says())
        say('     one shared page fails ...')
        fail(pages[len(pages) // 2].frame)
        waited(lambda: not five.running(), 20)
        for line in [line for line in kernel_says()[said:] if 'Memory failure' in line]:
            say(f'     Linux: {line.split("] ", 1)[-1]}')
        told('unreadable', 0)
        check('all five machines have stopped', not five.running(), f'{5 - len(five.running())} of 5')


def with_it(more):
    say('\n2. WITH THE PROTECTION')
    told('protect', 1)
    with Five('on') as five:
        check('the module made the spares by itself', settled() and number('layers') > 0)
        pages = five.pages()
        check('five machines run, and share pages of memory', len(five.running()) == 5 and len(pages) > more, f'{len(pages)} pages of 4 KiB')
        if failures:
            return
        told('spoil', 1)
        mended, one = number('mended'), pages[len(pages) // 2]
        say('     one shared page fails ...')
        check('it was rebuilt', fail(one.frame) == 0 and number('mended') == mended + 1, f'in {number("mend_ns") / 1000:.0f} microseconds')
        check('all five machines run on, with their memory right', five.check_on(), f'{len(five.running())} of 5')
        say(f'     {more} more fail, one after the other ...')
        rest = spread([page for page in pages if page is not one], more)
        answers = [fail(page.frame) for page in rest]
        check('all were rebuilt', not any(answers) and number('mended') == mended + 1 + more, f'{answers.count(0)} of {more}')
        check('all five machines run on, with their memory right', five.check_on(), f'{len(five.running())} of 5')
        say()
        for line in lines(status()):
            say(f'     {line}')


def main():
    options = argparse.ArgumentParser()
    options.add_argument('--more', type=int, default=100, help='pages that fail after the first, with the protection')
    options = options.parse_args()
    was, said, began = status()['protect'], len(kernel_says()), time.monotonic()
    say('The failures are simulated. No memory of this server is broken.')
    try:
        without()
        if not failures:
            with_it(options.more)
    finally:
        told('unreadable', 0)
        told('spoil', 0)
        told('protect', int(was))
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:3])
    say(f'\n{len(failures)} failed: {failures}' if failures else f'\nall good, in {time.monotonic() - began:.0f} seconds')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
