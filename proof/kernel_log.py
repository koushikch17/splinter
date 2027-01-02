#!/usr/bin/env python3
"""Keeps every line of Linux's log from the start of the server to the end of the test, and searches all of it for trouble.

usage: sudo proof/kernel_log.py keep FILE &     before the test. It ends when `search` says so
       sudo proof/kernel_log.py search FILE [TEST]     after that test. It ends with an error when there is trouble, or when a line is missing

dmesg alone would not do: it loses the oldest lines once the log is full, and nobody is told."""
import os
import re
import sys
import time

END = 'splinter: the test is over'
TROUBLE = re.compile(r'''\bBUG\b|WARNING|Oops|Call\ Trace|general\ protection|unable\ to\ handle|hung\ task|blocked\ for\ more\ than|lockup|LOCKUP|deadlock
    |\bstall|rcu.*(detected|starved)|UBSAN|KASAN|KCSAN|KFENCE|refcount|[Bb]ad\ page|list_(add|del)\ corruption|scheduling\ while\ atomic
    |put-away\ file\ failed|livepatch.*(fail|error)|virtax.*(fail|error)|Out\ of\ memory|oom-kill|LINES\ LOST''', re.X)
# Said by Linux itself on a healthy server, or asked for by a test.
KNOWN = re.compile(r'''Memory\ failure:\ 0x|virtax_\w+:\ module\ verification\ failed:\ signature
    |Speculative\ Return\ Stack\ Overflow:\ WARNING:\ See\ https|virtax_host:\ brain\ virtax_brain_(odd\d+|[0-9a-f]{10})\ gave\ an\ error\ for\ an\ answer''', re.X)
# Said by our module because the test asks for it, and trouble in every other test.
ASKED = {'proof/controls.py during': re.compile(r"virtax_attach: 7 pages of the machines' memory failed before\. They are not protected"),
         'proof/leaving.py': re.compile(r'virtax_attach: the disk does not take a page that failed on its way there\. The repair stays on')}
# The one crash that a test plants: a BUG() in the fault code of a brain that was loaded. These lines are known there, each once and only
# between the first and the end of that crash. A second crash, one in other code and any other trouble meanwhile are found as ever.
PLANTED = {'module/live/old_tests.sh test_hard.py crash': (
    re.compile(r'kernel BUG at c/fault\.c:\d+!$'), re.compile(r'Oops: invalid opcode: 0000 \[#1\] '),
    re.compile(r'RIP: 0010:virtax_memory_fault\+\S+ \[virtax_brain_[0-9a-f]{10}\]$'), re.compile(r'Call Trace:$'))}
# Left out when the whole log is printed, as there are thousands of them. They are searched all the same.
MANY = re.compile(r'Unhandled WRMSR|unimpl_wrmsr|apparmor=|systemd-fstab-generator|Memory failure: 0x')


def keep(file):
    log, expected = os.open('/dev/kmsg', os.O_RDONLY), None
    with open(file, 'w', buffering=1) as out:
        while True:
            try:
                record = os.read(log, 16384).decode(errors='replace')
            except BrokenPipeError:      # the log went round before we read it. The next number says how many are gone
                continue
            head, text = record.split(';', 1)
            level, number, at = head.split(',')[:3]
            number = int(number)
            if expected is not None and number != expected:
                out.write(f'0 {int(at) / 1e6:.6f} LINES LOST: {number - expected}\n')
            expected = number + 1
            out.write(f'{level} {int(at) / 1e6:.6f} {text.splitlines()[0]}\n')
            if END in text:
                return 0


def planted(linux, test):
    """The numbers of the lines that the planted crash made. None unless all of them are there, in their order."""
    wanted, known = list(PLANTED.get(test, ())), set()
    for number, line in linux:
        if wanted and wanted[0].search(line):
            known.add(number)
            del wanted[0]
            if not wanted:
                return known
        elif known and 'end trace' in line:
            break
    return set()


def search(file, test=''):
    asked = ASKED.get(test, re.compile(r'(?!)'))
    with open('/dev/kmsg', 'w') as log:
        log.write(f'{END}\n')
    until, lines = time.monotonic() + 30, []
    while not (lines and END in lines[-1]) and time.monotonic() < until:
        time.sleep(0.2)
        with open(file) as kept:
            lines = kept.read().splitlines()
    whole = bool(lines) and END in lines[-1]
    # A level of 8 or more is a program that writes to the log, not Linux.
    linux = [(number, line) for number, line in enumerate(lines) if int(line.split(' ', 1)[0]) < 8]
    crash = planted(linux, test)
    found = [(number, line) for number, line in linux if number not in crash and TROUBLE.search(line) and not KNOWN.search(line) and not asked.search(line)]
    print(f'{len(lines)} lines kept, {len(linux)} of them from Linux itself, {len(found)} with trouble')
    if crash:
        print(f'{len(crash)} lines are of the crash that this test asks for')
    for number, _ in found[:5]:
        print('\n'.join(['--', *lines[max(0, number - 3):number + 40]]))
    if found[5:]:
        print('-- and', *(line for _, line in found[5:200]), sep='\n')
    short = [line for line in lines if not MANY.search(line)]
    print(f"::group::Linux's log, without {len(lines) - len(short)} lines that come again and again", *short, '::endgroup::', sep='\n')
    if not whole:
        print('FAIL the log was not followed to its end')
    return bool(found) or not whole


if __name__ == '__main__':
    sys.exit({'keep': keep, 'search': search}[sys.argv[1]](*sys.argv[2:]))
