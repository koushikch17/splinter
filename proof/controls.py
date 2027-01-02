#!/usr/bin/env python3
"""The controls: each shows that a claim of the long test could have failed. One mode, one new server.

usage: proof/run.sh proof/controls.py FOLDER MODE     (after the attach module and brains.py)

gate      the same bad code under the same machines and the same pages, once with the gate and once without.
          With it no machine may notice. Without it machines must find wrong bytes
byte      one byte in one machine's memory is changed from outside. That machine must find it, and no other
no-repair a shared page fails and becomes unreadable, as in a broken chip. With the repair all machines go on. Without it all must end
deaf      code that does not tell the repair what it does must be refused, by name
before    a page failed while virtax's own code ran. The takeover must be refused, and the machines go on
build     an attach module made for another build of virtax_host must be refused before anything is changed

Each ends with an error when the harm does not come, or when it comes where it must not."""
import argparse
import os
import sys

import attached
import swap
from crowd import Crowd, byte_changed
from common import check, counted, failures, kernel_says, trouble
from splinter_mix import waited
from test_catch import fail, poisoned

NEXT_DOOR = 2      # of test_trial.FAULTS: it maps the page next door


def refail(pages, many=60):
    """Pages fail and are rebuilt, so that every machine must ask for them again: whoever answers now is the code on trial."""
    answers = [fail(frames.pop()) for page in pages[:many] if len(frames := set(page.frames().values())) == 1]
    return answers.count(0), len(answers)


def gate(folder, crowd):
    attached.on(folder)
    attached.insmod(f'{folder}/odd{NEXT_DOOR}/virtax_brain_odd{NEXT_DOOR}.ko')
    bad, known = f'virtax_brain_odd{NEXT_DOOR}', crowd.compared()
    for way in 'YN':
        swap.write('check_trial', way)
        pages = crowd.shared(known)
        before = crowd.counts()
        refused = attached.number('pages_wrong')
        attached.to(bad, trial=15000)
        print('     pages that failed meanwhile:', refail(pages), f'of {len(pages)}', flush=True)
        if way == 'Y':
            swap.settled(wait=30)
            check('with the gate: caught', (swap.read('last'), swap.read('brain')) == ('wrong', attached.BUILT_IN), f'{swap.read("wrong")}, {attached.number("pages_wrong") - refused} refused')
            wrong = crowd.wrong()
            check('with the gate no machine notices', not wrong, wrong)
        else:
            check('without the gate the module lets it answer', swap.read('state') == 'trial', swap.read('state'))
            found = waited(lambda: any(count and count[1] > was[1] for count, was in zip(crowd.counts(), before)), 60)
            counts = crowd.counts()
            check('WITHOUT THE GATE MACHINES FIND WRONG BYTES', bool(found), f'(looks, wrong): {counts}')
            if swap.read('state') == 'trial':
                swap.undo()
    swap.write('check_trial', 'Y')


def byte(folder, crowd):
    attached.on(folder)
    check('nobody finds anything before', not (wrong := crowd.wrong()), wrong)
    which = 2
    at = byte_changed(crowd, which)
    found = waited(lambda: [number for number, count in enumerate(crowd.counts()) if count and count[1]], 60)
    counts = crowd.counts()
    check('ONE CHANGED BYTE IS FOUND', bool(found), f'at {at:#x}, in the monitor {sorted(crowd.monitors)[which]}; (looks, wrong): {counts}')
    check('and only by the machine that has it', len(found or []) == 1 and all(counts), counts)


def no_repair(folder, crowd):
    attached.on(folder)
    swap.write('spoil', 1)
    pages = crowd.shared(crowd.compared())
    swap.write('unreadable', 1)
    check('with the repair the page is rebuilt', refail(pages, 1) == (1, 1))
    wrong = crowd.wrong()
    check('and all machines go on', not wrong, wrong)
    swap.write('protect', 0)
    said = len(kernel_says())
    refail(crowd.shared(crowd.compared())[7:], 1)
    gone = waited(lambda: not any(counted(each) for each in crowd.machines), 30)
    left = sum(bool(counted(each)) for each in crowd.machines)
    check('WITHOUT THE REPAIR ALL MACHINES END', bool(gone), f'{len(crowd.machines) - left} of {len(crowd.machines)}; {[line for line in kernel_says()[said:] if "Memory failure" in line][:2]}')
    swap.write('unreadable', 0)
    swap.write('protect', 1)


def deaf(folder, crowd):
    attached.on(folder)
    said = len(kernel_says())
    try:
        attached.insmod(f'{folder}/deaf/virtax_brain_deaf.ko')
        taken = 'it was taken'
    except attached.Refused as refused:
        taken = ''
        print('    ', refused)
    lines = [line for line in kernel_says()[said:] if 'refused brain virtax_brain_deaf' in line]
    check('CODE WITHOUT THE CALLS OF THE REPAIR IS REFUSED', not taken and not attached.loaded('virtax_brain_deaf'), taken)
    check('and the missing call is named', any('calls of virtax_repair_' in line for line in lines), lines)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)


def before(folder, crowd):
    # Linux marks it and leaves it there: the chip is well, so virtax's own code goes on giving it to machines.
    page = crowd.shared()[11]
    answer = fail(page.frame)
    check("on virtax's own code the page is marked as failed", poisoned(page.frame), f'Linux said {answer}')
    check('and the machines read on', not (wrong := crowd.wrong()), wrong)
    try:
        attached.on(folder)
        why = ''
    except (attached.Refused, OSError) as refused:
        why = str(refused)
    check('A PAGE THAT FAILED BEFORE STOPS THE TAKEOVER', bool(why), why or 'it was taken over, and the next machine that asks for the page ends')
    check("the machines are on virtax's own code", not attached.loaded() or swap.read('brain') == attached.STOCK)
    check('and go on', not (wrong := crowd.wrong()), wrong)


def build(folder, crowd):
    said = len(kernel_says())
    try:
        attached.insmod(f'{folder}/other/{attached.NAME}.ko')
        why = ''
    except attached.Refused as refused:
        why = str(refused)
    lines = [line for line in kernel_says()[said:] if attached.NAME in line]
    check('A MODULE MADE FOR ANOTHER BUILD IS REFUSED', bool(why) and not attached.loaded(), why)
    check('it says that the build differs', any('build' in line.lower() for line in lines), lines)
    check('and no function was sent elsewhere', not os.path.exists(attached.PATCH) and not any('enabling patch' in line for line in lines), lines)
    check('the machines go on', not (wrong := crowd.wrong()), wrong)
    attached.on(folder)      # the right one still goes in, so the refusal was not for another reason
    check('the one for this build is taken', attached.loaded())


MODES = {'gate': gate, 'byte': byte, 'no-repair': no_repair, 'deaf': deaf, 'before': before, 'build': build}


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('mode', choices=MODES)
    options = options.parse_args()
    said, crowd = len(kernel_says()), Crowd()
    MODES[options.mode](os.path.abspath(options.folder), crowd)
    if attached.loaded() and not failures:
        check('it is given back', attached.off() > 0)
    bad = trouble(kernel_says()[said:])
    check('Linux reports no trouble', not bad, bad[:5])
    print(f'{options.mode}: {len(failures)} failed: {failures}' if failures else f'{options.mode}: all good')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
