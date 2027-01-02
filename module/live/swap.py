#!/usr/bin/env python3
"""Orders a swap of the module's brain, the code that looks after the machines' memory, and waits until it has ended.

usage: sudo python3 module/live/swap.py load FILE.ko      loads a brain. It does nothing until it is ordered
       sudo python3 module/live/swap.py to NAME           swaps to it. NAME is a module's name or built-in
       sudo python3 module/live/swap.py first PROCESS     the next brain gets only the machine of this monitor, until all
       sudo python3 module/live/swap.py all               all machines follow the first
       sudo python3 module/live/swap.py confirm | undo    keeps the brain on trial, or brings the old one back
       sudo python3 module/live/swap.py show | calls      how things are | which brain was called how often, and where"""
import argparse
import os
import subprocess
import sys
import time

ATTACHED = '/sys/module/virtax_attach/parameters'     # there when virtax's own module was taken over
PLACE = os.environ.get('VIRTAX_HOST') or (ATTACHED if os.path.isdir(ATTACHED) else '/sys/module/virtax_host/parameters')     # another folder, to try this without the module
if PLACE == ATTACHED:
    os.environ['ATTACH'] = '1'      # split.py makes brains for that shell then
BUILT_IN = 'built-in'
FILES = ('brain', 'state', 'last', 'limit_ms', 'trial_ms', 'first', 'swaps', 'undos', 'refused', 'drain_us')


class Stuck(Exception):
    """A swap did not end in time."""


def read(name):
    with open(f'{PLACE}/{name}') as file:
        return file.read().strip()


def write(name, value):
    """OSError when the module says no: ENOENT, EBUSY, EALREADY or EINVAL."""
    with open(f'{PLACE}/{name}', 'wb', buffering=0) as file:      # with a buffer Python orders it again after a refusal
        file.write(str(value).encode())


def load(file):
    subprocess.run(['insmod', file], check=True)


def unload(name):
    """What rmmod says against it, nothing when the brain is gone."""
    ran = subprocess.run(['rmmod', name], capture_output=True, text=True)
    return (ran.stderr.strip() or f'rmmod ended with {ran.returncode}') if ran.returncode else ''


def settled(states=('idle',), wait=60):
    """Waits until the state is one of these, and says which."""
    until = time.monotonic() + wait
    while (state := read('state')) not in states:
        if time.monotonic() > until:
            raise Stuck(f'still {state} after {wait} s')
        time.sleep(0.01)
    return state


def to(name, wait=60):
    """Swaps to a brain. Says how it ended, or `trial` when it waits for confirm or undo, or `first` when it waits for all or undo."""
    write('brain', name)
    state = settled(('idle', 'trial', 'first'), wait)
    return read('last') if state == 'idle' else state


def to_all(wait=60):
    """Gives all machines to the brain that the first one is on."""
    write('all', 1)
    return read('last') if settled(('idle', 'trial'), wait) == 'idle' else 'trial'


def confirm(wait=60):
    write('confirm', 1)
    settled(wait=wait)
    return read('last')


def undo(wait=60):
    write('undo', 1)
    settled(wait=wait)
    return read('last')


def calls():
    """How often each brain was called, by way in: {brain: {way: count}}."""
    found = {}
    for brain, *ways in map(str.split, read('calls').splitlines()):
        found[brain] = {way: int(count) for way, count in (each.split('=') for each in ways)}
    return found


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('what', choices=('load', 'to', 'first', 'all', 'confirm', 'undo', 'show', 'calls'))
    options.add_argument('name', nargs='?')
    options = options.parse_args()
    if (options.what in ('load', 'to', 'first')) != bool(options.name):
        sys.exit('swap: load, to and first need a name, the others take none')
    if options.what == 'load':
        load(options.name)
    elif options.what == 'first':
        write('first', options.name)
    elif options.what == 'show':
        for name in FILES:
            print(f'{name:9}', read(name))
    elif options.what == 'calls':
        for brain, ways in calls().items():
            print(brain, *(f'{way}={count}' for way, count in ways.items()))
    else:
        wanted = {'to': 'done', 'all': 'done', 'confirm': 'done', 'undo': 'undone'}[options.what]
        try:
            ended = to(options.name) if options.what == 'to' else {'all': to_all, 'confirm': confirm, 'undo': undo}[options.what]()
        except (OSError, Stuck) as error:
            sys.exit(f'swap: {error}')
        print(f'{ended}. The brain is {read("brain")}, and the old one took {read("drain_us")} us to finish')
        return ended not in (wanted, 'trial', 'first')
    return 0


if __name__ == '__main__':
    sys.exit(main())
