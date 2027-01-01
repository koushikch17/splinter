#!/usr/bin/env python3
"""Brings new code of virtax's module to the machines that run, in one command: builds it, tries it on one machine, then on all, and keeps it.

usage: sudo python3 module/live/update.py FOLDER SOURCE [--seconds N] [--pages N] [--most N] [--first PROCESS]
FOLDER is the folder of build.sh, with its module loaded. SOURCE is the source of the new module, as virtax's installer lays it down.

On each of its two trials the new code must run for --seconds and hand out --pages pages, and the gate looks at every one of them.
If one is wrong, or there are too few within --most seconds, or this command is stopped, the old code comes back.
If this command is killed, the module brings the old code back by itself once the time is over.

It ends with 0: the new code is in place, 1: the old code is back, 2: nothing was tried."""
import argparse
import hashlib
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swap  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class Refused(Exception):
    """Nothing was tried."""


class Back(Exception):
    """The new code is not to be kept."""


def say(*what):
    print('update:', *what, flush=True)


def name_for(source):
    """The same source gets the same name, and another source another."""
    found = hashlib.sha256()
    for folder, folders, files in os.walk(source):
        folders.sort()
        for file in sorted(files):
            path = os.path.join(folder, file)
            found.update(os.path.relpath(path, source).encode() + b'\0')
            with open(path, 'rb') as text:
                found.update(hashlib.sha256(text.read()).digest())
    return f'virtax_brain_{found.hexdigest()[:10]}'


def built(folder, source, name):
    out = f'{folder}/{name}'
    for command in ([sys.executable, f'{HERE}/split.py', source, out, 'brain', name], ['make', '-s', '-C', out, f'SYMBOLS={folder}/host/Module.symvers']):
        ran = subprocess.run(command, capture_output=True, text=True, errors='replace')
        if ran.returncode:
            errors = [line for line in ran.stderr.splitlines() if 'error' in line.lower()] or ran.stderr.splitlines()[-5:]
            raise Refused('it does not build:\n' + '\n'.join(errors[:8]))
    return f'{out}/{name}.ko'


def load(file, name):
    if os.path.exists(f'/sys/module/{name}'):
        return
    ran = subprocess.run(['insmod', file], capture_output=True, text=True)
    if ran.returncode:
        says = subprocess.run(['dmesg'], capture_output=True, text=True, errors='replace').stdout.splitlines()
        why = [line.split('virtax_host: ', 1)[1] for line in says if 'virtax_host: refused' in line]
        raise Refused(f'the module does not take it: {why[-1] if why else ran.stderr.strip()}')


def monitors():
    """The monitors of the machines that run, the oldest first: it is the least likely to go meanwhile."""
    found = []
    for process in filter(str.isdigit, os.listdir('/proc')):
        try:
            with open(f'/proc/{process}/stat') as file:
                before, after = file.read().rsplit(')', 1)
        except OSError:
            continue
        if before.split('(', 1)[1] == 'virtax-vmm':
            found.append((int(after.split()[19]), int(process)))
    return [process for _, process in sorted(found)]


def order(name, first, most):
    """Starts the trial. The module takes the time and the machine with the order, so neither stays behind for the next swap."""
    swap.write('check_trial', 'Y')
    try:
        swap.write('trial_ms', (most + 10) * 1000)
        swap.write('first', first)
        swap.write('brain', name)
    finally:
        swap.write('first', 0)
        swap.write('trial_ms', 0)


def watch(state, options):
    """Waits until the new code has done enough. Back when it went wrong, or did too little."""
    start, unsure, began = int(swap.read('pages_checked')), int(swap.read('pages_unsure')), time.monotonic()
    while True:
        now, pages, took = swap.read('state'), int(swap.read('pages_checked')) - start, time.monotonic() - began
        if now != state:
            raise Back('the module went back')
        if took >= options.seconds and pages >= options.pages:
            return say(f'{pages} pages in {took:.0f} s, none was wrong. The gate could not tell for {int(swap.read("pages_unsure")) - unsure}')
        if took >= options.most:
            raise Back(f'only {pages} pages in {took:.0f} s, which says too little')
        time.sleep(0.1)


def one_machine(name, first, options):
    """The trial on one machine. False when that machine went before the end, which says nothing about the new code."""
    try:
        order(name, first, options.most)
    except ProcessLookupError:
        return False
    say(f'one machine has the new code, that of process {first}. All others are on the old')
    try:
        watch('first', options)
        ended = swap.to_all()
    except (Back, OSError) as error:
        swap.settled(('idle', 'first', 'trial'))
        if swap.read('last') == 'gone' and swap.read('state') == 'idle':
            say('that machine has ended')
            return False
        raise Back(error) from None
    if ended != 'trial':
        raise Back(ended)
    return True


def tried(name, options):
    """Both trials. Comes back when the new code is kept."""
    found = [options.first] if options.first else monitors()
    if not any(one_machine(name, first, options) for first in found):
        if options.first or monitors():
            raise Refused('no machine stayed for as long as the trial takes')
        say('no machine runs, so there is none to go first')
        order(name, 0, options.most)
        if swap.settled(('idle', 'trial')) != 'trial':
            raise Back(swap.read('last'))
    say('all machines have the new code, on trial')
    watch('trial', options)
    try:
        swap.confirm()
    except OSError:
        raise Back('the module went back') from None
    if (swap.read('brain'), swap.read('last')) != (name, 'done'):
        raise Back('the module went back')


def back(old):
    """Makes sure that the old code is there again, and says how it came back."""
    try:
        swap.write('undo', 1)
    except OSError:
        pass      # the module has done it already
    swap.settled(wait=120)
    now, last = swap.read('brain'), swap.read('last')
    if now != old:
        raise swap.Stuck(f'the brain is {now}, not {old}')
    return f'the new code gave {swap.read("wrong")}' if last == 'wrong' else last


def stop(*_):
    raise KeyboardInterrupt


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('source')
    options.add_argument('--seconds', type=int, default=20)
    options.add_argument('--pages', type=int, default=20)
    options.add_argument('--most', type=int, default=300)
    options.add_argument('--first', type=int, default=0)
    options = options.parse_args()
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, stop)
    folder, source = os.path.abspath(options.folder), os.path.abspath(options.source)
    name = loaded = None
    try:
        if swap.read('state') != 'idle':
            raise Refused('another swap is under way')
        old, name = swap.read('brain'), name_for(source)
        if name == old:
            raise Refused('this code is in place already')
        say(f'the machines are on {old}. Building {name}')
        load(built(folder, source, name), name)
        loaded = True
        began = time.monotonic()
        try:
            tried(name, options)
        except Refused:
            raise
        except BaseException as error:      # whatever it was, the old code must come back
            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, signal.SIG_IGN)
            how = back(old)
            said = swap.unload(name)
            say(f'WENT BACK to {old} after {time.monotonic() - began:.1f} s: {how}. {"This command was stopped" if isinstance(error, KeyboardInterrupt) else error}')
            if said:
                say(f'{name} is still loaded: {said}')
            return 1
    except (Refused, OSError, KeyboardInterrupt) as error:
        if loaded:
            swap.unload(name)
        say(f'NOTHING CHANGED: {error or "this command was stopped"}')
        return 2
    say(f'DONE. All machines are on {name}, and none was stopped')
    say(f'to go back: sudo python3 {HERE}/swap.py to {old}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
