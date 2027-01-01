#!/usr/bin/env python3
"""The 15 kinds of planted bad code of module/live/test_trial.py, on a stock virtax_host that is taken over.

usage: sudo python3 proof/faults.py FOLDER [--old built-in|stock]     (after the attach module and brains.py)
It needs no machine, and none may run: each kind is tried without the gate first, and would harm them. Processes use the memory
as a machine would. Without the gate there must be harm, or the kind proves nothing. With the gate there must be none.
--old says which code has to come back: ours, with the repair on, or virtax's own."""
import argparse
import os
import sys

import attached
import swap
from test_trial import DISK, FAULTS, OnDisk, bad_brain, check, failures, good_brain, held, one_first

AWAY = '/var/tmp/proof-faults-away'


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--old', choices=(attached.BUILT_IN, attached.STOCK), default=attached.BUILT_IN)
    options.add_argument('--away', default=AWAY)
    options.add_argument('--only', type=int, nargs='*', default=range(len(FAULTS)))
    options = options.parse_args()
    folder = os.path.abspath(options.folder)
    control = os.open('/dev/virtax-control', os.O_RDWR)
    before = held(control)
    attached.on(folder, repair=False)
    if options.old == attached.STOCK:
        attached.to(attached.STOCK)
    else:
        swap.write('arm', 1)
    swap.BUILT_IN = options.old      # what test_trial.py goes back to
    swap.write('trial_ms', 120000)
    try:
        good_brain(folder, control, options.away)
        for number in options.only:
            what, *_, says = FAULTS[number]
            file, brain = f'{folder}/odd{number}/virtax_brain_odd{number}.ko', f'virtax_brain_odd{number}'
            bad_brain(file, brain, what, says, control, OnDisk(control, options.away) if what == DISK else None)
            if what == 'forgets to copy':
                one_first(folder, file, brain, control)
    finally:
        swap.write('trial_ms', 0)
        swap.write('first', 0)
        swap.write('check_trial', 'Y')
        if swap.read('state') in ('trial', 'first'):
            swap.undo()
    check('it is given back', attached.off() > 0 and not attached.loaded())
    after = held(control)
    check('virtax\'s module holds what it held before', after == before, f'{before} {after}')
    print(f'faults: {len(failures)} checks failed' if failures else f'faults: all right, {len(list(options.only))} kinds, back to {options.old}')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
