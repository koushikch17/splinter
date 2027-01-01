#!/usr/bin/env python3
"""Attacks "one machine first" and update.py while seven machines check their memory.

usage: sudo python3 module/live/test_hard.py FOLDER PART [--seed N] [--rounds N]     (after build.sh and load.sh)

storm     swaps without a break, each with a machine that goes first. At a random moment all follow, or it is undone, or the time ends, or that
          machine is killed. Every end must be true to what it says, and no machine may notice
command   update.py two at a time, killed at random moments, and with the first machine killed under it
bad       new code that is wrong only on the machines that do not go first, and code that is right but slow
hang      new code that never comes back from a fault. No machine may be lost
crash     new code that crashes in the kernel, the same
hang1     new code that passes the exam and then hangs on a real machine. That one is lost, the others must not be
crash1    the same with a crash

the last four leave a server that must be started again. Use one that is thrown away."""
import argparse
import contextlib
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(1, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'first'))
import swap
from common import check, failures, kernel_says, make, monitors, trouble
from splinter_mix import Copy, Failed, capture, end, vx, waited
from test_fix import OLD_FROM, OLD_IS
from test_refuse import SOURCE
from test_trial import counts
from test_update import Points, changed, goes_on, released, start, update
from update import name_for

FAULT = r'^(static vm_fault_t virtax_memory_fault\(struct vm_fault \*vmf\)\n\{\n)'

HANG = '\t\tfor (;;)\n\t\t\tschedule_timeout_uninterruptible(HZ);\n'
CRASH = '\t\tBUG();\n'


def vmms():
    found = set()
    for process in monitors():
        try:
            with open(f'/proc/{process}/comm') as file:
                if file.read().startswith('virtax-vmm'):
                    found.add(process)
        except OSError:
            pass
    return found


class Crowd:
    """Machines from one point, each checking its memory all the time."""
    def __init__(self, point, size):
        self.point, self.made, self.size, self.all = point, 0, size, {}
        self.fill()

    def fill(self):
        """New machines in place of those that were killed."""
        while len(self.all) < self.size:
            before = vmms()
            copy = Copy(self.point, f'live-hard-{self.made}', wait=60)
            self.made += 1
            new = vmms() - before
            assert copy.running and len(new) == 1, f'{copy.why} {new}'
            self.all[new.pop()] = copy

    def kill(self, process):
        """As when its monitor crashes. virtax may start it again, so it is removed after."""
        os.kill(process, signal.SIGKILL)
        return self.all.pop(process)

    def wrong(self, but=()):
        """What is not right with the machines: each must go on and never have been wrong."""
        found = []
        for process, copy in self.all.items():
            if process not in but:
                good, more = goes_on(copy.id)
                if not good:
                    found.append((process, more))
        return found

    def gone(self):
        for copy in self.all.values():
            copy.end()


def put_away(copy):
    """Removes a machine whose monitor was killed. virtax needs a moment to let its disk go."""
    def once():
        try:
            copy.end()
            return True
        except Failed as failed:
            if 'no such machine' in str(failed):      # an earlier try took the machine, and not its disk
                with contextlib.suppress(Failed):
                    vx('disk', 'remove', copy.disk)
                return True
            if 'has not let the disk go yet' not in str(failed):
                raise
            return False
    assert waited(once, 60), 'virtax keeps the disk of a machine that is gone'


def storm(folder, to, machine, crowd, options):
    brains = ('virtax_brain_a', 'virtax_brain_b')
    for brain in brains:
        swap.load(f'{folder}/{brain[-1]}/{brain}.ko')
    before, lies, seen, killed = counts(), [], {}, []
    until = time.monotonic() + 900
    for number in range(options.rounds):
        if time.monotonic() > until:
            break
        old = swap.read('brain')
        new = random.choice([brain for brain in (*brains, swap.BUILT_IN) if brain != old])
        first = random.choice(list(crowd.all))
        act = random.choice(('all', 'all', 'all', 'undo', 'time', 'kill', 'kill and all') if number % 4 == 0 else ('all', 'all', 'undo', 'time'))
        trial, pause, then = random.choice((30, 100, 1000, 5000)), random.uniform(0, 0.06), random.choice(('confirm', 'confirm', 'undo', 'time'))
        if act == 'time' or then == 'time':
            trial = min(trial, 1000)
        errors = []

        def write(name, value):
            try:
                swap.write(name, value)
            except OSError as error:
                errors.append(f'{name}: {error.strerror}')
        swap.write('trial_ms', trial)
        swap.write('first', first)
        swap.write('brain', new)
        time.sleep(pause)
        if 'kill' in act:
            killed.append(crowd.kill(first))
        if 'all' in act:
            write('all', 1)
            try:
                if swap.settled(('idle', 'trial')) == 'trial' and then != 'time':
                    write(then, 1)
            except OSError as error:
                errors.append(str(error))
        elif act == 'undo':
            write('undo', 1)
        swap.settled(wait=30)
        now, last = swap.read('brain'), swap.read('last')
        may = {'undo': {'undone', 'expired'}, 'time': {'expired'}, 'kill': {'gone', 'expired'}}.get(act, {'done', 'undone', 'expired', 'gone', 'limit'})
        if now != (new if last == 'done' else old) or last not in may or (last == 'done') > (then == 'confirm'):
            lies.append(f'round {number}: {act}, {then}, {trial} ms: {last}, {old} -> {new} is {now}, {errors}')
        seen[last] = seen.get(last, 0) + 1
        if killed and len(crowd.all) < crowd.size - 2:
            for copy in killed:
                put_away(copy)
            killed.clear()
            crowd.fill()
    for copy in killed:
        put_away(copy)
    swap.write('first', 0)
    swap.write('trial_ms', 0)
    total = {what: count - before[what] for what, count in counts().items()}
    check(f'{options.rounds} swaps, and each ended as it says', sum(seen.values()) == options.rounds and not lies, f'{sum(seen.values())} {seen} {lies[:5]}')
    check('each way to end was seen', {'done', 'undone', 'expired', 'gone'} <= set(seen), seen)
    check('the gate looked and blamed nobody', total['checked'] > 1000 and not total['wrong'], total)
    wrong = crowd.wrong()
    check('no machine noticed', not wrong, wrong)


def never_all_at_once(lines):
    """The swaps that the kernel tells of which had no machine first."""
    return [line for line in kernel_says()[lines:] if 'swap from brain' in line]


def command(folder, to, machine, crowd, options):
    lines = len(kernel_says())
    old, new = f'{to}/old/usr/src/virtax-host-0.1.27', SOURCE
    quick = ('--seconds', 2, '--pages', 5, '--most', 15)
    print('== two at a time', flush=True)
    for number in range(8):
        before = swap.read('brain')
        both = []
        for source in random.sample((old, new), 2) if number % 2 else (random.choice((old, new)),) * 2:
            both.append((source, start(folder, source, *quick)))
            time.sleep(random.choice((0, 0, 0.1, 1, 5)))
        said = [(name_for(source), ran.communicate(timeout=300)[0], ran.returncode) for source, ran in both]
        swap.settled(wait=60)
        now = swap.read('brain')
        won = [name for name, _, ended in said if ended == 0]
        check('two commands at once: what they say is true', all(ended in (0, 1, 2) for *_, ended in said) and 'Traceback' not in ''.join(text for _, text, _ in said)
              and (now in won if won else now == before), f'{before[-10:]} -> {now[-10:]}, {[ended for *_, ended in said]} {[text[-160:] for _, text, ended in said if ended]}')
        check('and the settings are as they were', [swap.read(each) for each in ('first', 'trial_ms')] == ['0', '0'])
    print('== killed at random', flush=True)
    for _ in range(12):
        before = swap.read('brain')
        source = old if name_for(old) != before else new
        ran = start(folder, source, *quick[:-1], 6)
        after = random.uniform(0, 22)
        try:
            ran.wait(after)
        except subprocess.TimeoutExpired:
            ran.kill()
        ran.communicate()
        swap.settled(wait=60)
        now = swap.read('brain')
        check('killed: the code is the old, or the new if it was done', now == (name_for(source) if swap.read('last') == 'done' and now != before else before) and (ran.returncode or now != before),
              f'after {after:.1f} s: {ran.returncode}, {swap.read("last")}, {before[-10:]} -> {now[-10:]}')
    print('== the first machine is killed under it', flush=True)
    for _ in range(4):
        before = swap.read('brain')
        source = old if name_for(old) != before else new
        victim = sorted(crowd.all)[0]
        ran = start(folder, source, *quick, *(('--first', victim) if random.random() < 0.3 else ()))
        try:
            swap.settled(('first',), 120)
            time.sleep(random.uniform(0, 1.5))
            copy = crowd.kill(victim)
            said = ran.communicate(timeout=300)[0]
            put_away(copy)
        finally:
            ran.kill()
        now = swap.read('brain')
        check('the first machine is killed: what the command says is true', now == (name_for(source) if ran.returncode == 0 else before) and 'Traceback' not in said, f'{ran.returncode} {said[-300:]}')
        crowd.fill()
    print('== and then an update like any other', flush=True)
    source = old if name_for(old) != swap.read('brain') else new
    ended, said = update(folder, source)
    check('it goes well', ended == 0 and swap.read('brain') == name_for(source))
    at_once = never_all_at_once(lines)
    check('no new code ever got all machines before one', not at_once, at_once[:3])
    wrong = crowd.wrong()
    check('no machine noticed', not wrong, wrong)


def bad(folder, to, machine, crowd, options):
    first = min(vmms(), key=lambda process: os.stat(f'/proc/{process}').st_ctime_ns)
    before, busy = swap.read('brain'), [Points(copy.id) for copy in list(crowd.all.values())[:3]]
    for what, body, says in (
            ('right on the first machine and wrong on all others', f'\tif (current->tgid != {first} && !strncmp(current->group_leader->comm, "virtax-vmm", 10) && (vmf->pgoff & 63) == 13)\n\t\treturn VM_FAULT_SIGBUS;\n', 'an error for an answer'),
            ('right, but takes 50 ms for each fault', '\tschedule_timeout_uninterruptible(HZ / 20);\n', 'slow')):
        print(f'== code that is {what}', flush=True)
        source = changed(to, f'bad{len(body)}', 'c/fault.c', FAULT, r'\1' + body)
        ended, said = update(folder, source, '--first', first)
        check(f'code that is {what} is not kept', ended == 1 and says in said and swap.read('brain') == before, f'{ended} {swap.read("last")}')
        if swap.read('brain') != before:
            swap.to(before)
        wrong = crowd.wrong()
        check('no machine noticed', not wrong, wrong)
    for points in busy:
        points.ended()


def lost(folder, to, machine, crowd, body, what, only=False):
    """New code that no undo can save the first machine from."""
    before, victim = swap.read('brain'), sorted(crowd.all)[0]
    busy = Points(crowd.all[victim].id)
    source = changed(to, 'lost', 'c/fault.c', FAULT, r'\1\tif ((vmf->pgoff & 63) == 13' + (f' && current->tgid == {victim}' if only else '') + ')\n' + body)
    began = time.monotonic()
    ran = start(folder, source, '--first', victim, '--seconds', 60, '--most', 120)
    try:
        said = ran.communicate(timeout=300)[0]
    except subprocess.TimeoutExpired:
        ran.kill()
        said = 'it never ended\n' + ran.communicate()[0]
    print('    ' + said.strip().replace('\n', '\n    '), flush=True)
    check(f'{what}: the command sees it, goes back and says that a call is stuck', ran.returncode == 1 and 'WENT BACK' in said and 'stuck' in said and 'Traceback' not in said,
          f'{ran.returncode} after {time.monotonic() - began:.0f} s, {swap.read("state")}')
    check('it was found in the exam, before any machine had it' if not only else 'it passed the exam, and one machine had it', only == ('one machine has' in said) and 'all machines have' not in said)
    check('the machines are on the old code', swap.read('brain') == before)
    busy.stop.set()
    wrong = crowd.wrong(but=(victim,) if only else ())
    check('and go on with their memory right', not wrong, wrong)
    with Copy(crowd.point, 'live-hard-after', wait=60) as copy:
        good, more = goes_on(copy.id) if copy.running else (False, copy.why)
    check('a new machine still starts', good, more)


def hang(folder, to, machine, crowd, options):
    lost(folder, to, machine, crowd, HANG, 'code that hangs')


def crash(folder, to, machine, crowd, options):
    lost(folder, to, machine, crowd, CRASH, 'code that crashes')


def hang1(folder, to, machine, crowd, options):
    lost(folder, to, machine, crowd, HANG, 'code that hangs on one real machine', only=True)


def crash1(folder, to, machine, crowd, options):
    lost(folder, to, machine, crowd, CRASH, 'code that crashes on one real machine', only=True)


PARTS = {part.__name__: part for part in (storm, command, bad, hang, crash, hang1, crash1)}


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('part', choices=PARTS)
    options.add_argument('--seed', type=int, default=int.from_bytes(os.urandom(4), 'little'))
    options.add_argument('--rounds', type=int, default=300)
    options = options.parse_args()
    print(f'hard: {options.part}, --seed {options.seed}', flush=True)
    random.seed(options.seed)
    folder, machine, point, crowd, points = os.path.abspath(options.folder), None, None, None, None
    ruins = options.part in ('hang', 'crash', 'hang1', 'crash1')
    lines = len(kernel_says())
    with tempfile.TemporaryDirectory() as to:
        try:
            released(OLD_FROM, OLD_IS, f'{to}/old')
            machine = make('live-hard')
            point = capture(machine, 'live-hard-start')
            crowd, points = Crowd(point, 6), Points(machine)
            PARTS[options.part](folder, to, machine, crowd, options)
            good, more = goes_on(machine)
            check('the machine they all come from goes on', good, more)
            check('points were taken all the time', not points.ended() and points.taken > 5 and not points.wrong, f'{points.taken} {points.wrong[:2]}')
        except BaseException:
            check('the test came to its end', False, traceback.format_exc())
        finally:
            if points:
                points.ended()
            if not ruins:
                if swap.read('state') in ('trial', 'first'):
                    swap.undo()
                if swap.read('brain') != swap.BUILT_IN:
                    swap.to(swap.BUILT_IN)
                for name in os.listdir('/sys/module'):
                    if name.startswith('virtax_brain_'):
                        said = swap.unload(name)
                        check(f'{name} can be taken out', not said, said)
                crowd and crowd.gone()
                if machine:
                    end(machine)
                if point:
                    vx('point', 'remove', point)
    if not ruins:
        found = trouble(kernel_says()[lines:])
        check('Linux reports no trouble', not found, found[:5])
    print(f'hard: {len(failures)} checks failed' if failures else 'hard: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
