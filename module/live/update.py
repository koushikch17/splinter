#!/usr/bin/env python3
"""Brings new code of virtax's module to the machines that run, in one command: builds it,
tries it on memory of no machine, then on one machine, then on all, and keeps it.

usage: sudo python3 module/live/update.py FOLDER SOURCE [--seconds N] [--pages N] [--most N] [--first PROCESS ...]
FOLDER is the folder of build.sh, with its module loaded. SOURCE is the source of the new module, as virtax's installer lays it down.

First comes an exam on memory that belongs to no machine. Only code that passes gets a machine.
On each of its two trials after that the new code must run for --seconds and hand out --pages pages, and the gate looks at every one of them.
If one is wrong, if a fault hangs, if faults take far longer than in the old code, or if there are too few within --most seconds, or this command is stopped, the old code comes back.
If this command is killed, the module brings the old code back by itself once the time is over.

It ends with 0: the new code is in place, 1: the old code is back, 2: nothing was tried."""
import argparse
import contextlib
import fcntl
import glob
import hashlib
import itertools
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swap  # noqa: E402
import exam as exams  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = '/run/virtax-update.lock'      # held by the one at work. It also keeps what an exam has made and not yet taken away
EXAM = 60      # seconds
LAST = 3       # the last look, in seconds. The module does not keep code in which a fault has been for more than one
SLOW, SLOW_US = 10, 2000      # so many times the old code's time for a fault, and never less than this
FAIR = 5       # seconds before new code is called slow. The first pages may all come from the disk, and then right code is slow too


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
    """In a folder of its own: when an earlier command was killed, its compiler may still be at work."""
    for left in glob.glob(f'{folder}/building-*'):
        shutil.rmtree(left, ignore_errors=True)
    with tempfile.TemporaryDirectory(prefix='building-', dir=folder) as out:
        made(folder, source, out, name)
        os.replace(f'{out}/{name}.ko', f'{folder}/{name}.ko')
    return f'{folder}/{name}.ko'


def made(folder, source, out, name):
    for command in ([sys.executable, f'{HERE}/split.py', source, out, 'brain', name], ['make', '-s', '-C', out, f'SYMBOLS={folder}/host/Module.symvers']):
        ran = subprocess.run(command, capture_output=True, text=True, errors='replace')
        if ran.returncode:
            errors = [line for line in ran.stderr.splitlines() if 'error' in line.lower()] or ran.stderr.splitlines()[-5:]
            raise Refused('it does not build:\n' + '\n'.join(errors[:8]))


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
        swap.write('trial_ms', (most + 10 + LAST) * 1000)
        swap.write('first', first)
        swap.write('brain', name)
    finally:
        swap.write('first', 0)
        swap.write('trial_ms', 0)


def timed():
    return int(swap.read('faults_timed')), int(swap.read('faults_ns'))


def pace(options):
    """How long a fault takes in the code that runs now, in microseconds. None when there were too few to say."""
    was = swap.read('check_always')
    try:
        swap.write('check_always', 'Y')
        start = timed()
        time.sleep(min(options.seconds, 5))
        faults, ns = (now - then for now, then in zip(timed(), start))
    finally:
        swap.write('check_always', was)
    return ns / faults / 1000 if faults >= 20 else None


def too_slow(before, options):
    """Says so when the faults since `before` took far longer than in the old code."""
    faults, ns = (now - then for now, then in zip(timed(), before))
    if faults < 20 or ns / faults / 1000 <= max(SLOW * (options.pace or 0), SLOW_US):
        return ''
    return f'it is too slow: {ns / faults / 1000:.0f} us for a fault' + (f', and the old code takes {options.pace:.0f}' if options.pace else '')


def examined(name):
    """The new code serves memory that belongs to no machine. Back when it fails."""
    exam = exams.Exam()
    say('no machine has the new code yet. First it has to pass an exam, on memory that belongs to none')
    try:
        order(name, exam.id, EXAM)
        before, wrong, until, said = timed(), swap.read('pages_wrong'), time.monotonic() + EXAM, None
        exam.start()
        while said is None:
            said = exam.result(0.1)
            slow = time.monotonic() > until - EXAM + FAIR and too_slow(before, argparse.Namespace(pace=None))
            if swap.read('state') != 'first':
                raise Back('it failed the exam')
            if slow:
                raise Back(f'it failed the exam: {slow}')
            if time.monotonic() > until:
                raise Back('it failed the exam: it never came to the end')
        if said != 'none':
            raise Back(f'it failed the exam: {said}')
        swap.undo()
        if swap.read('pages_wrong') != wrong:      # found a moment before the undo, so the module did not say it that way
            raise Back(f'it failed the exam: it gave {swap.read("wrong")}')
        say(f'passed: {timed()[0] - before[0]} faults, and every byte was right')
    finally:
        if swap.read('state') == 'first':
            swap.write('undo', 1)
        if not exam.over():
            say('the process of the exam does not come back from the new code')


def show(process):
    """Has a machine ask for each page that it uses again, 64 MiB at a time. A machine that runs for long asks for few by itself."""
    for piece in itertools.count():
        try:
            swap.write('show', f'{process} {piece}')
        except OSError:      # the end of its memory, or the machine is gone, or the trial is over: watch says which
            return
        time.sleep(0.01)


def watch(state, options):
    """Waits until the new code has done enough. Back when it went wrong, or did too little."""
    start, unsure, began = int(swap.read('pages_checked')), int(swap.read('pages_unsure')), time.monotonic()
    before = timed()
    while True:
        now, pages, took = swap.read('state'), int(swap.read('pages_checked')) - start, time.monotonic() - began
        slow = took >= min(FAIR, options.seconds) and too_slow(before, options)
        if now != state:
            raise Back('the module went back')
        if slow:
            raise Back(slow)
        if blind := int(swap.read('pages_unsure')) - unsure:      # failed pages, before the repair is on
            raise Back(f'the gate could not tell for {blind} pages, and code is only kept when it could for every one')
        if took >= options.seconds and pages >= options.pages:
            return say(f'{pages} pages in {took:.0f} s, none was wrong')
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
        show(first)
        watch('first', options)
        ended = swap.to_all()
    except (Back, OSError) as error:
        with contextlib.suppress(swap.Stuck):
            swap.settled(('idle', 'first', 'trial'), 5)
        if swap.read('last') == 'gone' and swap.read('state') == 'idle':
            say('that machine has ended')
            return False
        raise Back(error) from None
    if ended != 'trial':
        raise Back(ended)
    return True


def tried(name, options):
    """The exam and both trials. Comes back when the new code is kept."""
    examined(name)
    found = options.first or monitors()
    if not any(one_machine(name, first, options) for first in found):
        if options.first or monitors():
            raise Refused('no machine stayed for as long as the trial takes')
        say('no machine runs, so there is none to go first')
        order(name, 0, options.most)
        if swap.settled(('idle', 'trial')) != 'trial':
            raise Back(swap.read('last'))
    say('all machines have the new code, on trial')
    for process in monitors():
        show(process)
    watch('trial', options)
    # Code may begin to hang only after a while. So each machine asks for its pages once more, at the very end, and has time to hang.
    for process in monitors():
        show(process)
    watch('trial', argparse.Namespace(**{**vars(options), 'seconds': LAST, 'pages': 0}))
    while True:
        try:
            swap.confirm()
            break
        except BlockingIOError:      # a fault has been in the new code for more than a second. It ends, or the module goes back
            time.sleep(0.1)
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
    stuck = ''
    try:
        swap.settled(wait=15)
    except swap.Stuck:      # the old code is in place, but the new one cannot be taken out
        stuck = 'a call is stuck in the new code, and no other swap can start before this server does. Whoever made that call is lost'
    now, last = swap.read('brain'), swap.read('last')
    if now != old and not stuck:
        swap.to(old)
        now = swap.read('brain')
    if now != old:
        raise swap.Stuck(f'the brain is {now}, not {old}')
    return stuck or {'wrong': f'the new code gave {swap.read("wrong")}', 'crashed': 'the new code crashed in the kernel, and whoever made that call is lost'}.get(last, last)


def stop(*_):
    raise KeyboardInterrupt


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('source')
    options.add_argument('--seconds', type=int, default=20)
    options.add_argument('--pages', type=int, default=20)
    options.add_argument('--most', type=int, default=300)
    options.add_argument('--first', type=int, nargs='+', help='the monitors of the machines that may go first, the next when one has ended')
    options = options.parse_args()
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, stop)
    folder, source = os.path.abspath(options.folder), os.path.abspath(options.source)
    name = loaded = None
    alone = open(LOCK, 'a+')      # noqa: SIM115  held until this process ends, however it ends
    try:
        fcntl.flock(alone, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say('NOTHING CHANGED: another update is under way')
        return 2
    exams.notes = alone
    try:
        if swap.read('state') != 'idle':
            raise Refused('another swap is under way')
        alone.seek(0)
        exams.sweep(alone)
        alone.truncate(0)
        old, name = swap.read('brain'), name_for(source)
        if name == old:
            raise Refused('this code is in place already')
        say(f'the machines are on {old}. Building {name}')
        load(built(folder, source, name), name)
        loaded = True
        options.pace = pace(options)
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
