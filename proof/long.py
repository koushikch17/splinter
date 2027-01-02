#!/usr/bin/env python3
"""The long test. A stock virtax_host is taken over and given back again and again, under machines that run all the time.

Envoy with one client that never opens a second connection, and a machine that compares its memory, with four copies of it. All the time
copies start and end, points are taken and removed, and virtax merges the layers they leave. While our code answers, a shared
page fails each second, the code is swapped each 20 seconds, and each 5 minutes code with a planted fault goes on trial.
The failed pages and the bad code are simulated. The machines, Envoy, its client, the takeover and the swaps are real.

usage: proof/run.sh proof/long.py FOLDER [--minutes 60] [--lives 10] [--heal] [--away no|apart|both] [--out long.json]

--minutes  all of it. The first and the last tenth are virtax's own code alone, to compare the client's gaps with
--lives    how often it is taken over and given back in between
--heal     Envoy's real bug is set off each 10 minutes and healed by Splinter. That needs virtax's programs with our changes (the module stays stock)
--away     memory is put away to disk in every second life. apart: the repair is off in those. both: it is on"""
import argparse
import json
import os
import sys
import threading
import time
import traceback
from collections import Counter

import attached
import swap
from client import Client
from crowd import Busy, Crowd, Failing
from common import check, failures, trouble
from splinter_mix import end, waited
from test_swap import MORE_TROUBLE, Control, follow, total

GOOD = ('virtax_brain_a', 'virtax_brain_b', attached.BUILT_IN)
# Faults of test_trial.py that a start of a copy or a repaired page shows. The others need a case that may not come in 30 seconds: faults.py tries all 15.
LOUD = (2, 0, 5, 6, 7, 9, 11)
ASKS = 3       # how often a heal that Splinter refused is asked for, each time of a machine that is as it was
AWAY = '/var/tmp/proof-away'
COUNTERS = ('merges', 'handed_over', 'unread', 'swaps', 'undos', 'pages_checked', 'pages_unsure', 'pages_wrong')
began = time.monotonic()


def say(*words):
    print(f'{(time.monotonic() - began) / 60:6.1f} min', *words, flush=True)


class Log:
    """Every line of Linux's log from now on. In an hour dmesg would lose the first ones."""
    def __init__(self):
        file = os.open('/dev/kmsg', os.O_RDONLY | os.O_NONBLOCK)
        os.lseek(file, 0, os.SEEK_END)
        self.lines, self.over = [], threading.Event()
        self.thread = threading.Thread(target=follow, args=(file, self.lines, self.over), daemon=True)
        self.thread.start()

    def trouble(self):
        self.over.set()
        self.thread.join(20)
        return trouble(self.lines) + [line for line in self.lines if MORE_TROUBLE.search(line)]


class Lives:
    """What was done, as we count it, and what the module says it did, added up over all lives."""
    def __init__(self, folder, options):
        self.folder, self.options = folder, options
        self.on, self.off, self.late = [], [], []
        self.swaps = self.caught = self.heals = self.turn = self.bad = 0
        self.module, self.account = Counter(), Counter()
        self.failed = []    # pages that failed in each life with the repair on
        self.away = []      # of each life with memory put away: the most bytes that were on the disk at one time

    def brains(self):
        for name in ('a', 'b'):
            attached.insmod(f'{self.folder}/{name}/virtax_brain_{name}.ko')

    def swap(self):
        """To the next right code, with a short trial: the gate compares every page, then we keep it."""
        self.turn += 1
        new = GOOD[self.turn % len(GOOD)]
        if new == swap.read('brain'):
            return
        said = attached.to(new, trial=20000)
        if said == 'trial':
            time.sleep(3)
            said = attached.confirm() if swap.read('state') == 'trial' else swap.read('last')
        self.swaps += said == 'done'
        if said != 'done' or swap.read('brain') != new:
            check(f'right code is kept: {new}', False, f'{said}: {swap.read("wrong")}')

    def bad_code(self):
        number = LOUD[self.bad % len(LOUD)]
        self.bad += 1
        old, name = swap.read('brain'), f'virtax_brain_odd{number}'
        attached.insmod(f'{self.folder}/odd{number}/{name}.ko')
        before = attached.number('pages_wrong')
        attached.to(name, trial=30000)
        swap.settled(wait=45)
        good = swap.read('last') == 'wrong' and swap.read('brain') == old
        self.caught += good
        check(f'bad code {number} is caught, and {old} is back', good, f'{swap.read("last")}: {swap.read("wrong")}; {attached.number("pages_wrong") - before} refused')
        if left := swap.unload(name):
            check('bad code can be taken out', False, left)

    def gate(self):
        """What the gate says of all lives. A page that it was not sure of is one that it did not compare, so that count always stands beside the wrong ones."""
        return f'{self.module["pages_checked"]} pages looked at, {self.module["pages_wrong"]} wrong and refused, {self.module["pages_unsure"]} not compared'

    def count(self):
        for name in COUNTERS:
            self.module[name] += attached.number(name)
        self.account.update(attached.account())


class Envoy:
    """Envoy with its real bug in it, and what Splinter needs to heal it: virtax's programs must have our changes."""
    def __init__(self):
        from envoy_machine import make, tool
        self.machine, self.tool = make('proof-envoy'), tool
        self.client, self.words, self.held, self.refused = Client(self.machine), None, [], []
        self.programs = tool(self.machine, 'ids')

    def bug(self):
        """Two clients are counted, the one of machine/run and ours. So three uncounted ones must go for the count to be below zero."""
        for words in (('limit', 'false'), ('visit',), ('visit',), ('visit',), ('limit', 'true')):
            self.tool(self.machine, *words)
            time.sleep(0.5)

    def health(self):
        from envoy_machine import health
        return health(self.machine)[0]

    def search(self):
        """Splinter finds the word, in this machine, before anything is taken over."""
        from search_once import search_envoy
        self.words = search_envoy(self, say)
        return self.words

    def heal(self, name):
        """Splinter may refuse, and then the machine must be as it was. It is asked again, as who uses it would, ASKS times in all. Each refusal is counted and shown."""
        import health_envoy
        import tempfile
        sys.path.insert(1, os.path.join(attached.ROOT, 'heal'))
        from safe_heal import Refused, options_of, safe_heal
        self.bug()
        if self.health() != 'sick':
            return 'the bug did not come'
        for ask in range(1, ASKS + 1):
            with tempfile.TemporaryDirectory() as to:
                options = options_of([self.machine, '--words', '-', '--health', '-', '--undo', f'{to}/undo.json'])
                try:
                    done = safe_heal(self.machine, self.words, health_envoy.check, options, f'{name}{ask}-')
                except Refused as refused:
                    self.refused.append(str(refused))
                    print(f'     heal refused, ask {ask}: {refused}', flush=True)
                    if (now := self.health()) != 'sick':
                        return f'refused ({refused}), and then the machine was {now}, not sick as before'
                    continue
            self.held.append(done['held_us'])
            return '' if self.health() == 'healthy' else 'not healthy after the heal'
        return f'refused {ASKS} times: {self.refused[-ASKS:]}'

    def end(self):
        end(self.machine)


def life(number, lives, until, envoy, failing, control):
    """Takes over, does everything until `until`, and gives back."""
    options, client = lives.options, envoy.client
    away = options.away != 'no' and number % 2 == 1
    repair = not (away and options.away == 'apart')
    client.phase = 'take over'
    lives.on.append(attached.on(repair))
    lives.brains()
    swap.write('spoil', 1)
    client.phase = 'ours, put away' if away else 'ours'
    if away:
        control.put_away(AWAY, total(control.held()) * 2 // 3)
        lives.away.append(0)
    failed = failing.failed
    if repair:
        failing.on()
    started = time.monotonic()
    next_swap, next_bad, next_heal = started + options.swap, started + options.bad, started + options.every_heal
    try:
        while time.monotonic() < until and not failures:
            now = time.monotonic()
            if away:
                lives.away[-1] = max(lives.away[-1], control.held()['put_away'])
            if now >= next_bad:
                lives.bad_code()
                next_bad += options.bad
            elif envoy.words and now >= next_heal:
                client.phase = 'heal'
                said = envoy.heal(f'proof-heal-{lives.heals}-')
                lives.heals += not said
                check('Envoy is stuck, and healed on this server', not said, said)
                client.phase = 'ours, put away' if away else 'ours'
                next_heal += options.every_heal
            elif now >= next_swap:
                lives.swap()
                next_swap += options.swap
            if client.wrong:
                check('the client is answered', False, client.wrong)
            time.sleep(0.2)
    finally:
        if repair:
            failing.off()
            lives.failed.append(failing.failed - failed)
        if away:
            control.put_away(AWAY)      # no limit: what is on the disk comes back when it is asked for
    lives.count()
    client.phase = 'give back'
    lives.off.append(attached.off())
    client.phase = 'stock again'


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--minutes', type=float, default=60)
    options.add_argument('--lives', type=int, default=10)
    options.add_argument('--heal', action='store_true')
    options.add_argument('--away', choices=('no', 'apart', 'both'), default='no')
    options.add_argument('--fail', type=float, default=1, help='seconds between two failed pages')
    options.add_argument('--swap', type=float, default=20)
    options.add_argument('--bad', type=float, default=300)
    options.add_argument('--every-heal', type=float, default=600)
    options.add_argument('--out')
    options = options.parse_args()
    folder, log, control = os.path.abspath(options.folder), Log(), Control()
    if options.away != 'no':
        with open(AWAY, 'wb') as file:
            os.posix_fallocate(file.fileno(), 0, 2 << 30)
    lives, crowd, busy, failing, result = Lives(folder, options), None, None, None, {}
    envoy = Envoy()
    try:
        if options.heal:
            check('Splinter finds the word', bool(envoy.search()))
        crowd = Crowd()
        busy, failing = Busy(crowd), Failing(crowd, options.fail)
        say('all run. The machines:', *crowd.machines, 'Envoy:', envoy.machine)
        start, seconds = time.monotonic(), options.minutes * 60
        calm, each = seconds / 10, seconds * 0.8 / options.lives
        envoy.client.phase = 'stock'
        time.sleep(calm)
        for number in range(options.lives):
            life(number, lives, start + calm + each * (number + 1), envoy, failing, control)
            counts = crowd.counts()
            say(f'life {number + 1}: taken over in {lives.on[-1]:.1f} s, given back in {lives.off[-1]:.1f}. Pages: {failing.told()}. '
                f'The gate: {lives.gate()}. {lives.swaps} swaps, {lives.caught} of {lives.bad} bad ones caught, {lives.heals} heals, {len(envoy.refused)} refused and asked again. '
                f'{busy.copies} copies, {busy.points} points. (looks, wrong): {counts}. The client: {envoy.client.answers} answers, longest gaps {envoy.client.told()}')
            check('no machine has found a wrong byte', all(count is None or count[1] == 0 for count in counts), counts)
            if failures:
                break
        envoy.client.phase = 'stock again'
        time.sleep(0 if failures else calm)
        result = judge(lives, crowd, busy, failing, envoy)
    except BaseException:
        check('the test came to its end', False, traceback.format_exc())
    finally:
        # A module that is still in place after a failure is left there: the workflow prints what it says of itself.
        bad = log.trouble()
        check('Linux reports no trouble', not bad, bad[:5])
        if not failures:
            tidy(crowd, envoy, control, options)
        print('    ', json.dumps(result))
        if options.out:
            with open(options.out, 'w') as file:
                json.dump({**result, 'minutes': round((time.monotonic() - began) / 60, 1), 'failed checks': failures}, file, indent=1)
    print(f'long: {len(failures)} checks failed: {failures}' if failures else 'long: all right')
    return bool(failures)


def judge(lives, crowd, busy, failing, envoy):
    client, module = envoy.client, lives.module
    wrong = crowd.wrong()
    counts = crowd.counts()
    check('no machine found a wrong byte, ended, or started again', not wrong, wrong)
    check('the machines did look', sum(count[0] for count in counts if count) > 100, counts)
    check('the copies that started meanwhile were right', busy.ended() and busy.copies > 0 and not busy.bad, f'{busy.copies} copies, {busy.points} points {busy.bad[:4]}')
    failing.ended()
    check('every failed page has one end, and it is a good one', failing.failed == sum(failing.ends.values()) and failing.ends['rebuilt'] > 0 and not failing.bad(),
          f'{failing.told()}; {failing.skipped} not shared any more, {failing.none} times none was shared')
    check('pages failed in every life with the repair on', lives.failed and min(lives.failed) > 20, lives.failed)
    account = {name: count for name, count in lives.account.items() if count}
    check('the module counts the same', account == {name: count for name, count in {'failed': failing.failed, **{name: failing.ends[end] for name, end in failing.ENDS.items()}}.items() if count}, account)
    check('no machine saw anything else in a failed page', not failing.wrong, f'{failing.right} looks right, {failing.own} times a machine had written there; {failing.wrong[:4]}')
    if lives.options.heal:
        check('Envoy was healed', lives.heals > 0, f'{lives.heals} heals, and {len(envoy.refused)} refused before that: {envoy.refused}')
    check('all bad code was caught', lives.bad == lives.caught > 0, f'{lives.caught} of {lives.bad}')
    # In each life the module also counts the swap from virtax's own code to ours.
    check('the swaps add up', module['swaps'] == lives.swaps + len(lives.on) and module['undos'] == lives.bad, f'{module["swaps"]} {module["undos"]}')
    check('it was taken over and given back each time', len(lives.on) == len(lives.off) == lives.options.lives, f'{len(lives.on)} {len(lives.off)}')
    if lives.options.away != 'no':
        check('memory was put away in every second life', len(lives.away) == lives.options.lives // 2 > 0 and min(lives.away) > 16 << 20, f'{[most >> 20 for most in lives.away]} MiB at most')
    check('the client was answered on its one connection all the time, and no answer was missing or twice', client.ended() and client.answers > 1000, f'{client.answers} answers {client.wrong}')
    check("Envoy's programs are the same", envoy.tool(envoy.machine, 'ids') == envoy.programs, envoy.programs)
    check('the gate could tell for every page', module['pages_unsure'] == 0, module['pages_unsure'])
    print('     the gate:', lives.gate())
    print(f'     taken over in {min(lives.on):.1f} to {max(lives.on):.1f} s, given back in {min(lives.off):.1f} to {max(lives.off):.1f} s')
    print(f'     the gaps between two answers, and the longest in ms: {client.told()}')
    return {'machine looks': counts, 'pages': {'failed': failing.failed, **failing.ends, **{name: getattr(failing, name) for name in ('skipped', 'none', 'right', 'own')}},
            'put away': lives.away, 'module': module, 'account': lives.account, 'swaps': lives.swaps, 'bad code': [lives.caught, lives.bad], 'heals': lives.heals, 'refused': envoy.refused, 'held_us': envoy.held,
            'lives': [[round(on, 1), round(off, 1)] for on, off in zip(lives.on, lives.off)], 'copies': busy.copies, 'points': busy.points,
            'answers': client.answers, 'gaps': {phase: [client.gaps[phase], round(client.longest[phase], 1)] for phase in client.gaps}}


def tidy(crowd, envoy, control, options):
    envoy.end()
    crowd.end()
    if options.away != 'no':
        def let_go():
            try:
                control.put_away()
                return True
            except Exception:
                return False
        check('the file for memory can go', waited(let_go, 60))
        os.remove(AWAY)


if __name__ == '__main__':
    sys.exit(main())
