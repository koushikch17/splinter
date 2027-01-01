#!/usr/bin/env python3
"""Heals a running machine only after the same heal has cured a fresh copy of it.

usage: sudo -E env PATH=$PATH python3 heal/safe_heal.py MACHINE --words order.json --health CHECK.py [--undo undo.json]

order.json is what `vx machine heal --words` takes; CHECK.py is what mixed/virtax_runner.py takes.
1. Captures the machine as it is now and starts a copy. The copy must be sick.
2. Heals the copy with `vx machine heal`. It must become healthy and stay so.
3. Heals the machine. If a word changed since step 1, nothing was written, and it begins again.
4. If the machine is not healthy then, the heal is taken back.
When it is killed on the way, ask the same again: it removes what was left and goes on from where the machine is."""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import WORD, Failed, capture, start_id, vx
from virtax_runner import TidyCopy, clean_all, judge, load_check, log, stop, trouble, Stopped

CONFLICT = 4      # how vx ends when a word did not hold what was expected
MOST_WORDS = 64
TIDY_TIMES = 5
LOOKS = 4           # how often a healed machine is asked that gives no clear answer


class Refused(Exception):
    """The machine is not healed, and is as it was."""


class Live:
    """The machine itself, as a health check sees a copy."""

    def __init__(self, machine):
        self.id = machine

    def lines(self, wait=3):
        try:
            ran = subprocess.run(['vx', 'machine', 'logs', self.id], capture_output=True, text=True, errors='replace', timeout=wait)
        except subprocess.TimeoutExpired:
            return []
        return ran.stdout.splitlines()


def look(check, machine, limit, began):
    """What the check says of a machine; void when its Linux had an oops, or stopped or started again."""
    outcome, why = judge(check, machine, limit)
    wrong = trouble(machine, began) if outcome != 'void' else ''
    return ('void', wrong) if wrong else (outcome, why)


def stays(check, machine, limit, began, watch):
    """Looks now, and again after `watch` seconds."""
    first = look(check, machine, limit, began)
    if first[0] != 'healthy':
        return first
    time.sleep(watch)
    return look(check, machine, limit, began)


def heal(machine, words, undo=None):
    """vx machine heal. Gives how long the machine was held, or None when a word had changed."""
    order = [f'{at}:{expect}:{write}' for at, expect, write in words]
    more = ['--undo', undo] if undo else []
    try:
        ran = subprocess.run(['vx', '--json', 'machine', 'heal', machine, *order, *more], capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        raise Failed('vx machine heal did not answer: the heal may have been done or not') from None
    if ran.returncode == CONFLICT and '"differing"' in ran.stderr + ran.stdout:      # a machine that stopped is a conflict too
        return None
    if ran.returncode:
        raise Failed(f'vx machine heal: {(ran.stderr + ran.stdout).strip()[-300:]}')
    answer = json.loads(ran.stdout)
    if answer.get('lost'):
        raise Failed(f'the words were written, but the machine stays paused: its disk {answer["lost"]} cannot be reached')
    return answer.get('held_us', 0)


def holds(machine, values):
    """Whether the machine holds all these values now. It is asked as a heal that writes what is there."""
    order = [f'{at}:{value}:{value}' for at, value in values]
    ran = subprocess.run(['vx', '--json', 'machine', 'heal', machine, *order], capture_output=True, text=True, timeout=40)
    if ran.returncode not in (0, CONFLICT):
        raise Failed(f'vx machine heal: {(ran.stderr + ran.stdout).strip()[-300:]}')
    return ran.returncode == 0 and json.loads(ran.stdout).get('healed') is True


def value(memory, at):
    memory.seek(at)
    return f'{int.from_bytes(memory.read(WORD), "little"):016x}'


def practise(machine, words, check, options, name, began):
    """Heals a fresh copy. Gives the words with the values that the machine held just now."""
    point = capture(machine, name)
    try:
        with TidyCopy(point, name, keep=True, net=options.net) as copy:
            if not copy.running:
                raise Refused(f'the copy did not start: {copy.why}')
            with open(copy._file('mem'), 'rb') as memory:
                now = [(at, value(memory, at), write) for at, _, write in words]
            outcome, why = look(check, copy, options.limit, began)
            if outcome != 'sick':
                raise Refused(f'a fresh copy is {outcome}, not sick: there is nothing to practise on {why}'.strip())
            if heal(copy.id, now) is None:
                raise Refused('the words change all the time: even the copy held others a moment later')
            outcome, why = stays(check, copy, options.limit, began, options.watch)
            if outcome != 'healthy':
                raise Refused(f'the heal did not cure the copy: it is {outcome} {why}'.strip())
            return now
    finally:
        vx('point', 'remove', point)


def safe_heal(machine, words, check, options, name):
    """Gives what was done. Raises Refused when the machine was left as it was."""
    live, began = Live(machine), start_id(machine)
    outcome, why = look(check, live, options.limit, began)
    if os.path.exists(options.undo):
        earlier = undo_of(options.undo, machine, words)
        if earlier and outcome == 'healthy':
            return {'healed': True, 'already': True, 'tries': 0, 'undo': options.undo}
        if not earlier or outcome != 'sick' or not holds(machine, [(at, back) for at, _, back in earlier]):
            raise Failed(f'{options.undo} is there already, and may be needed to take an earlier heal back')
        # The file is made before the order is sent. The words hold what was there before it, so it was never done.
        os.replace(options.undo, options.undo + '.unused')
        log(f'{options.undo} is of a heal that was not done: it is now {options.undo}.unused')
    if outcome != 'sick':
        raise Refused(f'the machine is {outcome}, not sick {why}'.strip())
    for attempt in range(1, options.tries + 1):
        now = practise(machine, words, check, options, f'{name}{attempt}', began)
        changed = [at for (at, expect, _), (_, held, _) in zip(words, now) if expect != held]
        if changed:
            log(f'since the search these words changed: {[hex(at) for at in changed]}. The value to write is still the one the search found')
        log(f'try {attempt}: the heal cured a fresh copy')
        held = heal(machine, now, options.undo)
        if held is None:
            log(f'try {attempt}: the machine changed a word since its copy was made. Nothing was written')
            continue
        for _ in range(LOOKS):         # virtax may be away for a moment: that is no reason to take a good heal back
            outcome, why = stays(check, live, options.limit, began, options.watch)
            if outcome != 'void':
                break
            time.sleep(3)
        if outcome != 'healthy':
            back = heal(machine, [(at, write, expect) for at, expect, write in now])
            if back is None:
                raise Failed(f'the machine is {outcome} after the heal, and a word has changed since, so it was NOT taken back: {options.undo}')
            os.remove(options.undo)
            raise Refused(f'the machine was {outcome} after the heal, so the heal was taken back {why}'.strip())
        return {'healed': True, 'tries': attempt, 'held_us': held, 'changed': changed, 'undo': options.undo,
                'words': [{'at': at, 'was': was, 'now': new} for at, was, new in now]}
    raise Refused(f'a word changed before each of {options.tries} heals')


def undo_of(path, machine, words):
    """The words of an undo file, or None when it is not for this heal of this machine."""
    try:
        undo = read_order(path, machine)
    except (Failed, OSError, ValueError, KeyError, TypeError):
        return None
    return undo if [(at, now) for at, now, _ in undo] == [(at, new) for at, _, new in words] else None


def read_order(path, machine):
    with open(path) as file:
        order = json.load(file)
    if order.get('machine', machine) != machine:
        raise Failed(f'{path} is for the machine {order["machine"]}')
    words = [(word['at'], word['expect'], word['write']) for word in order['words']]
    if not 0 < len(words) <= MOST_WORDS:
        raise Failed(f'{path} has {len(words)} words: 1 to {MOST_WORDS} can be healed')
    return words


def tidy(name):
    """Removes the copies and points of this run. virtax may be away for a moment, so it is asked a few times."""
    for left in reversed(range(TIDY_TIMES)):
        try:
            good = clean_all(name)
            for point in vx('point', 'list')['points']:
                if (point.get('name') or '').startswith(name):
                    vx('point', 'remove', point['id'])
            if good:
                return True
        except Failed as failed:
            log(f'cleaning up: {failed}')
        if left:
            time.sleep(3)
    log(f'something named {name} may be left: the next safe_heal removes it')
    return False


def tidy_after_the_dead():
    """Removes what runs of this program that were killed outright left. Their process number is in the names."""
    listed = [one for what in ('machine', 'disk', 'point') for one in vx(what, 'list')[what + 's']]
    found = [re.match(r'splinter-heal-(\d+)-', one.get('name') or '') for one in listed]
    for name in {match[0] for match in found if match and not os.path.exists(f'/proc/{match[1]}')}:
        log(f'removing what an earlier run left: {name}')
        tidy(name)


def options_of(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('machine')
    parser.add_argument('--words', required=True, help='the words, as vx machine heal takes them')
    parser.add_argument('--health', required=True, help='a Python file with check(copy, limit)')
    parser.add_argument('--undo', help='where to keep what takes the heal back (default: undo-MACHINE.json)')
    parser.add_argument('--net', help='a net for the copy. Without one it cannot reach anybody')
    parser.add_argument('--tries', type=int, default=3)
    parser.add_argument('--limit', type=float, default=10, help='seconds a health check may take')
    parser.add_argument('--watch', type=float, default=3, help='seconds until the second look')
    options = parser.parse_args(arguments)
    options.undo = options.undo or f'undo-{options.machine}.json'
    return options


def main():
    options = options_of()
    name = f'splinter-heal-{os.getpid()}-'
    for sign in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sign, stop)
    try:
        tidy_after_the_dead()
        done = safe_heal(options.machine, read_order(options.words, options.machine), load_check(options.health), options, name)
        print(json.dumps(done))
        return 0
    except Refused as refused:
        print(json.dumps({'healed': False, 'why': str(refused)}))
        return 4
    except (Failed, OSError, ValueError, KeyError) as failed:
        log(f'safe_heal: {failed!r}' if isinstance(failed, KeyError) else f'safe_heal: {failed}')
        return 1
    except Stopped:
        log('safe_heal: stopped. If the undo file exists, the machine may have been healed')
        return 130
    finally:
        tidy(name)


if __name__ == '__main__':
    sys.exit(main())
