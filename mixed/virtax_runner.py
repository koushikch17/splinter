#!/usr/bin/env python3
"""Compares two points of one machine, and answers questions about mixed machines on virtax.

  virtax_runner.py pair --healthy POINT --sick POINT --case NAME --out pair.json
  virtax_runner.py run  --healthy POINT --sick POINT --health CHECK.py [--parallel 4]

`run` reads one JSON question a line and writes one JSON answer a line, as the contract says.
Only answers go to stdout. Runs as root on the worker, beside splinter_mix.py."""
import argparse
import importlib.util
import json
import mmap
import os
import queue
import re
import select
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from splinter_mix import DIRECTORY, WORD, Copy, Failed, cards_of, differing, memory_of, start_id, vx

OUTCOMES = ('healthy', 'sick', 'void')
MOST_PIECES = 1 << 20     # virtax takes no more pieces than this in one mix
QUARANTINED = '. Copies are in quarantine, on a network with nobody else: does the check need a neighbour?'
OOPSED = 1 << 7           # the bit Linux sets in its "tainted" number after an oops

NET_HELP = """a network for the cards of the copies, in place of an empty one for each. On the network of the real machine
they reach its neighbours and, unless its egress forbids it, the world, as if they were that machine, also when they are half wrong"""
SILENT = 1.0              # with --quick: after so many seconds without an answer, a copy is only waited for


class Stopped(BaseException):
    """Someone asked this program to stop."""


class Asked:
    """Whether someone did. While `quiet`, that is only noted here, and the program looks at it where it can end well:
    an exception out of nowhere could leave the lock of a queue taken for ever."""
    stop = quiet = False


def lines_until_stopped():
    """The lines of stdin. Raises Stopped when someone asks for that.

    Linux may hand a signal to any thread that is just coming out of the start of a program, where Python holds signals
    back. A read in the main thread then goes on as if none had come, and that is for ever when no question comes. So
    a signal also writes into a pipe, and that wakes the main thread whichever thread the signal went to."""
    wake, woken = os.pipe()
    os.set_blocking(wake, False)
    os.set_blocking(woken, False)
    before, stdin, rest = signal.set_wakeup_fd(woken, warn_on_full_buffer=False), sys.stdin.fileno(), []
    try:
        while not Asked.stop:
            ready = select.select([stdin, wake], [], [])[0]
            if wake in ready:
                os.read(wake, 512)
            if stdin in ready and not Asked.stop:
                given = os.read(stdin, 1 << 16)
                rest.append(given)
                if given and b'\n' not in given:
                    continue
                *lines, last = b''.join(rest).split(b'\n')
                rest = [last]
                for line in lines if given else [last]:
                    if Asked.stop:
                        break
                    yield line
                if not given:
                    return
        raise Stopped
    finally:
        signal.set_wakeup_fd(before)
        os.close(wake)
        os.close(woken)


def log(*words):
    print(*words, file=sys.stderr, flush=True)


# ---- points and their memory ----

def point_id(wanted):
    """The id of a point given by id or by name."""
    points = vx('point', 'list')['points']
    found = [point['id'] for point in points if wanted in (point['id'], point.get('name'))]
    if len(found) != 1:
        raise Failed(f'{len(found)} points are called {wanted}: one was expected')
    return found[0]


def cached_memory(point, options, name):
    """The memory of a point, from the cache when it is there. A point never changes, so its id is enough."""
    os.makedirs(options.cache, mode=0o700, exist_ok=True)
    path = f'{options.cache}/{point}.mem'
    if not os.path.exists(path):
        log(f'reading the memory of {point}')
        with open(path + '.part', 'wb') as file:
            file.write(memory_of(point, name, net=options.net))
        os.rename(path + '.part', path)
    with open(path, 'rb') as file:
        return mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)


def both(options, name):
    """The ids of the two points and their memories."""
    healthy, sick = point_id(options.healthy), point_id(options.sick)
    if healthy == sick:
        raise Failed('the healthy and the sick point are the same')
    if options.quick:       # both at once; a stop waits until they are read
        with ThreadPoolExecutor(2) as pool:
            memories = list(pool.map(lambda point: cached_memory(point, options, f'{name}-memory-{point}'), (healthy, sick)))
    else:
        memories = [cached_memory(point, options, name + '-memory') for point in (healthy, sick)]
    if len(memories[0]) != len(memories[1]):
        raise Failed('the two points do not have the same amount of memory')
    return {'healthy': healthy, 'sick': sick}, {'healthy': memories[0], 'sick': memories[1]}


# ---- leaving nothing behind ----

def remove_files(disk):
    for kind in ('mix', 'done', 'mem'):
        try:
            os.remove(f'{DIRECTORY}/{disk}.{kind}')
        except FileNotFoundError:
            pass


def remove_lost_files():
    """Removes the files whose disk is gone. A machine that was stopped while it started may write one
    after everything else was removed. A disk is always made before its files."""
    if not os.path.isdir(DIRECTORY):
        return
    files = os.listdir(DIRECTORY)
    disks = {disk['id'] for disk in vx('disk', 'list')['disks']}
    for name in files:
        if name.split('.')[0] not in disks:
            try:
                os.remove(f'{DIRECTORY}/{name}')
            except FileNotFoundError:
                pass


class TidyCopy(Copy):
    """A copy whose files go before its disk: a file without a disk could not be found by name any more."""

    def end(self):
        remove_files(self.disk)
        super().end()


def ours(what, begins):
    """The ids of the machines, disks or networks whose name begins with one of `begins`."""
    listed = vx(what, 'list')[what + 's']
    return [one['id'] for one in listed if (one.get('name') or '').startswith(tuple(begins))]


def clean(*begins):
    """Removes the machines, disks, networks and mix files with these names. True when none is left."""
    for _ in range(3):
        try:
            machines, disks, networks = (ours(what, begins) for what in ('machine', 'disk', 'network'))
        except Failed as failed:
            log(failed)
            continue
        if not machines and not disks and not networks:
            return True
        for disk in disks:
            remove_files(disk)
        orders = [('machine', 'stop', machine, '--force', '--wait') for machine in machines]
        orders += [('machine', 'remove', machine, '--disks', 'all') for machine in machines]
        orders += [('disk', 'remove', disk) for disk in disks]
        orders += [('network', 'remove', network) for network in networks]
        for order in orders:
            try:
                vx(*order)
            except Failed:
                pass          # already gone, or the next round removes it
        for disk in disks:
            remove_files(disk)    # a machine that was still starting may have written one more
    log('could not remove everything named', *begins)
    return False


def clean_all(*begins, late=True):
    """clean, and the files that a machine wrote while it was removed. `late`: whether one may still come."""
    good = clean(*begins)
    if late:
        time.sleep(1.5)
    remove_lost_files()
    return good


def clean_after_the_dead(name):
    """Removes what runners that were killed outright left. Their process number is in the names."""
    listed = [one for what in ('machine', 'disk', 'network') for one in vx(what, 'list')[what + 's']]
    found = [re.match(re.escape(name) + r'-(\d+)-', one.get('name') or '') for one in listed]
    dead = {match[0] for match in found if match and not os.path.exists(f'/proc/{match[1]}')}
    if dead:
        log('cleaning up after a runner that was killed')
        clean(*dead)
    remove_lost_files()


# ---- one mixed machine ----

def load_check(path):
    """The `check` function of a health file."""
    spec = importlib.util.spec_from_file_location('health', path)
    if spec is None or not os.path.exists(path):
        raise Failed(f'{path} is not a Python file')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, 'check', None)):
        raise Failed(f'{path} has no function check(copy, limit)')
    return module.check


def judge(check, copy, limit, go_on=None):
    """What the health check says, or void when it fails, is late or says something else. `go_on()` is asked again and
    again while nothing is said, when it is given: once it says no, the answer is not waited for."""
    said = []

    def ask():
        try:
            said.append(check(copy, limit))
        except Exception as error:
            said.append(('void', f'the health check failed: {error!r}'[:200]))

    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    if not go_on:
        asking.join(limit + 1)
    until = time.monotonic() + limit + 1
    while go_on and asking.is_alive() and time.monotonic() < until:
        if not go_on():
            return 'void', 'not waited for: its answer was not needed any more'
        asking.join(0.05)
    if not said:
        return 'void', f'no answer from the health check within {limit} s'
    try:
        outcome, why = said[0]
    except (TypeError, ValueError):
        outcome, why = None, ''
    if outcome not in OUTCOMES:
        return 'void', f'the health check gave no outcome: {said[0]!r}'[:200]
    return outcome, str(why)


def trouble(copy, began, seen=None):
    """What is wrong with a machine that did answer, or ''. A machine with a kernel oops proves nothing, and one
    whose Linux started again is not the copy any more: `began` is the start_id it should have. `seen` is given the one it has."""
    try:
        phase = vx('machine', 'get', copy.id, wait=5).get('phase')
        if phase != 'running':
            return f'the machine is {phase}'
        ran = subprocess.run(['vx', 'machine', 'fs', 'read', copy.id, '/proc/sys/kernel/tainted'],
                             capture_output=True, text=True, timeout=5)
        if int(ran.stdout) & OOPSED:
            return 'kernel oops'
        now = start_id(copy.id)
        if seen is not None:
            seen['start_id'] = now
        if began is None or now != began:
            return 'its Linux crashed and started again'
    except (Failed, ValueError, subprocess.TimeoutExpired) as error:
        return f'it answered, but then could not be looked at: {error}'
    return ''


class Mixer:
    """Starts mixed machines from the two points and judges them."""

    def __init__(self, points, memories, check, options, begins):
        self.points, self.memories, self.check = points, memories, check
        self.limit, self.net, self.begins = options.limit, options.net, begins
        self.count, self.lock = 0, threading.Lock()
        self.began = None       # the start_id of both points, told by the first plain copy
        self.record = None      # where every copy is written down, for somebody who wants to check

    def trial(self, base, parts, seen=None):
        """Starts `base` with `parts` put in, and gives its outcome and why."""
        with self.lock:
            self.count += 1
            name = f'{self.begins}{self.count}-'
        copy = None
        try:
            copy = TidyCopy(self.points[base], name, parts, net=self.net)
            if not copy.running:
                return 'void', 'did not start: ' + (copy.why or 'virtax did not say that the words were put in')
            outcome, why = judge(self.check, copy, self.limit)
            if outcome != 'void' and not parts and self.began is None:
                self.began = start_id(copy.id)
            wrong = trouble(copy, self.began, seen) if outcome != 'void' else ''
            return ('void', wrong) if wrong else (outcome, why)
        except Failed as failed:
            return 'void', f'runner: {failed}'
        finally:
            try:
                if copy:
                    copy.end()
                else:
                    clean(name)
            except Failed as failed:
                log(failed)
                clean(name)

    def ask(self, question):
        started = time.monotonic()
        wrong = bad_question(question, len(self.memories['sick']))
        if wrong:
            return {'id': question.get('id'), 'outcome': 'void', 'why': 'bad question: ' + wrong, 'ms': 0}
        other = self.memories['healthy' if question['base'] == 'sick' else 'sick']
        parts = [(at, other[at:at + length]) for at, length in question['take']]
        seen = {}
        outcome, why = self.trial(question['base'], parts, seen)
        answer = {'outcome': outcome, 'why': why, 'ms': round((time.monotonic() - started) * 1000)}
        self.write(question.get('id'), question['base'], question['take'], question.get('part', 'search'), {**answer, **seen})
        return {'id': question.get('id'), **answer}

    def write(self, number, base, take, part, answer):
        if self.record:
            with self.lock:
                print(json.dumps({'id': number, 'part': part, 'base': base, 'take': take, **answer}), file=self.record, flush=True)

    def values(self, question):
        """Both values of each word asked for, as numbers: biggest digit first."""
        size, asked = len(self.memories['sick']), question['values']
        if not isinstance(asked, list) or not all(type(at) is int and at % WORD == 0 and 0 <= at < size for at in asked):
            return {'id': question.get('id'), 'outcome': 'void', 'why': 'bad question: values holds a wrong address', 'ms': 0}
        return {'id': question.get('id'), 'values': [
            {'at': at, 'sick': number(self.memories['sick'], at), 'healthy': number(self.memories['healthy'], at)} for at in asked]}


class Places:
    """So many may work at a time. Who came first is first: a threading.Semaphore lets others overtake, again and again."""

    def __init__(self, count):
        self.free, self.line, self.lock = count, deque(), threading.Lock()

    def take(self):
        with self.lock:
            if self.free:
                self.free -= 1
                return
            turn = threading.Event()
            self.line.append(turn)
        turn.wait()

    def give(self):
        with self.lock:
            if self.line:
                self.line.popleft().set()      # the place goes over to this one and is never free
            else:
                self.free += 1


class QuickMixer(Mixer):
    """Asks the same and judges the same, but does not stand still for copies that are dead. Most of a search is spent
    waiting until the health check gives up on them. Here a copy that says nothing for SILENT seconds gives its place to
    the next one, and is waited for besides, as long as ever. `options.waiting` copies may be waited for like that."""

    def __init__(self, points, memories, check, options, begins):
        super().__init__(points, memories, check, options, begins)
        self.places = Places(options.parallel)
        self.dropped = -1       # questions up to this number need no answer any more; the first may have number 0
        self.untidy = False     # a copy did not start or end as it should, so a file may still come

    def drop(self, number):
        self.dropped = max(self.dropped, number)

    def reply(self, question, tell):
        """Gives the answer to `tell` as soon as it is known, and removes the copy after that."""
        asked = question.get('id')
        wrong = bad_question(question, len(self.memories['sick']))
        if wrong:
            return tell({'id': asked, 'outcome': 'void', 'why': 'bad question: ' + wrong, 'ms': 0})

        def needed():
            return not isinstance(asked, int) or asked > self.dropped
        came = time.monotonic()
        self.places.take()
        holds, started, steps = [True], time.monotonic(), {}

        def give_place():
            if holds:
                holds.clear()
                self.places.give()

        def after(step):
            steps[step] = round((time.monotonic() - started) * 1000) - sum(steps.values())
        copy, name = None, None
        try:
            if not needed():
                return tell({'id': asked, 'outcome': 'void', 'why': 'not started: its answer was not needed any more', 'ms': 0, 'dropped': True})
            other = self.memories['healthy' if question['base'] == 'sick' else 'sick']
            parts = [(at, other[at:at + length]) for at, length in question['take']]
            with self.lock:
                self.count += 1
                name = f'{self.begins}{self.count}-'
            seen = {}
            try:
                copy = TidyCopy(self.points[question['base']], name, parts, net=self.net)
                after('start')
                if not copy.running:
                    self.untidy = True
                    outcome, why = 'void', 'did not start: ' + (copy.why or 'virtax did not say that the words were put in')
                else:
                    since = time.monotonic()

                    def go_on():
                        if time.monotonic() - since > SILENT:
                            give_place()
                        return needed()
                    outcome, why = judge(self.check, copy, self.limit, go_on)
                    after('check')
                    wrong = trouble(copy, self.began, seen) if outcome != 'void' else ''
                    after('look')
                    outcome, why = ('void', wrong) if wrong else (outcome, why)
            except Failed as failed:
                self.untidy, outcome, why = True, 'void', f'runner: {failed}'
            answer = {'outcome': outcome, 'why': why, 'ms': round((time.monotonic() - started) * 1000)}
            self.write(asked, question['base'], question['take'], question.get('part', 'search'), {**answer, **seen, 'steps': steps, 'queued': round((started - came) * 1000)})
            tell({'id': asked, **answer})
        finally:
            try:
                if copy:
                    copy.end()
                elif name:
                    clean(name)
            except Failed as failed:
                log(failed)
                self.untidy = True
                clean(name)
            finally:
                give_place()


def number(memory, at):
    return f'{int.from_bytes(memory[at:at + WORD], "little"):016x}'


def bad_question(question, size):
    """Why the question cannot be asked, or None."""
    if question.get('base') not in ('sick', 'healthy'):
        return 'base is neither sick nor healthy'
    take = question.get('take')
    if not isinstance(take, list):
        return 'take is not a list'
    if len(take) > MOST_PIECES:
        return f'take has more than {MOST_PIECES} pieces'
    for piece in take:
        if not (isinstance(piece, list) and len(piece) == 2 and all(type(one) is int for one in piece)):
            return 'take holds something other than [address, length]'
        at, length = piece
        if at % WORD or length % WORD or length <= 0:
            return f'address {at} or length {length} is not a multiple of {WORD}'
        if at < 0 or at + length > size:
            return f'address {at} is outside the memory'
    end = 0
    for at, length in sorted(take):
        if at < end:
            return f'two pieces overlap at address {at}'
        end = at + length
    return None


# ---- the two commands ----

def pair(options, begins):
    write_pair(both(options, begins)[1], options)


def write_pair(memories, options):
    pages = differing(memories['healthy'], memories['sick'])
    # The bytes alone do not say what a page is used for, so every kind is "unknown".
    listed = [{'at': at, 'kind': 'unknown', 'words': words} for at, words in pages.items()]
    with open(options.out, 'w') as file:
        json.dump({'version': 1, 'case': options.case, 'memory': len(memories['sick']), 'pages': listed}, file)
    log(f'{len(pages)} pages and {sum(map(len, pages.values()))} words differ: {options.out}')


def run(options, begins):
    check = load_check(options.health)
    points, memories = both(options, begins)
    if options.pair:
        options.out = options.pair
        write_pair(memories, options)
    mixer = (QuickMixer if options.quick else Mixer)(points, memories, check, options, begins)
    if options.record:
        write_words(options.record, memories)
        mixer.record = open(f'{options.record}/copies.jsonl', 'w')
    controls(mixer, options.parallel)

    questions, speaking = queue.Queue(), threading.Lock()

    def answer(given):
        try:
            with speaking:
                print(json.dumps(given), flush=True)
        except BrokenPipeError:       # nobody reads the answers any more
            os.kill(os.getpid(), signal.SIGTERM)

    def work():
        while (question := questions.get()) is not None:
            try:
                if options.quick:
                    mixer.reply(question, answer)
                else:
                    answer(mixer.ask(question))
            except Exception as error:
                answer({'id': question.get('id'), 'outcome': 'void', 'why': f'runner: {error!r}'[:200], 'ms': 0})

    def drain():
        """What nobody has started is not started any more."""
        try:
            while True:
                questions.get_nowait()
        except queue.Empty:
            pass

    team = [threading.Thread(target=work, daemon=True) for _ in range(options.parallel + options.waiting)]
    Asked.quiet = True         # from here on copies are made by others, and each of them is waited for
    try:
        for worker in team:
            worker.start()
        answer({'ready': True, 'parallel': options.parallel, 'values': True, **({'quick': True, 'waiting': options.waiting} if options.quick else {})})
        for line in lines_until_stopped():
            if not line.strip():
                continue
            try:
                question = json.loads(line)
            except (ValueError, RecursionError):
                question = None
            if not isinstance(question, dict):
                answer({'id': None, 'outcome': 'void', 'why': 'bad question: not a JSON object', 'ms': 0})
            elif 'values' in question:
                answer(mixer.values(question))
            elif options.quick and type(question.get('drop')) is int:
                mixer.drop(question['drop'])       # nobody waits for the answers up to this one
            else:
                questions.put(question)
    finally:
        drained = False
        while True:
            if Asked.stop and not drained:
                drain()
                drained = True
            for _ in team:
                questions.put(None)
            for worker in team:
                while worker.ident and worker.is_alive() and drained == Asked.stop:
                    worker.join(0.2)
            if drained == Asked.stop:      # otherwise the stop came while the last questions were answered
                break
        options.tidy = options.quick and not mixer.untidy
        Asked.quiet = False
    if Asked.stop:
        raise Stopped


def write_words(folder, memories):
    """Every word that differs: its page, its place there, its sick and its healthy value."""
    os.makedirs(folder, exist_ok=True)
    with open(f'{folder}/words.txt', 'w') as file:
        for page, words in differing(memories['healthy'], memories['sick']).items():
            print(f'page {page:x}', file=file)
            for at in words:
                print(f'{at - page:x} {number(memories["sick"], at)} {number(memories["healthy"], at)}', file=file)


def controls(mixer, parallel):
    """The two plain copies must be what they are called, or no answer means anything."""
    seen = {'healthy': {}, 'sick': {}}
    with ThreadPoolExecutor(min(2, parallel)) as pool:
        asked = {base: pool.submit(mixer.trial, base, [], seen[base]) for base in ('healthy', 'sick')}
    for base, given in asked.items():
        outcome, why = given.result()
        mixer.write(0, base, [], 'control', {'outcome': outcome, 'why': why, **seen[base]})
        log(f'control: the plain {base} copy is {outcome} {why}')
        if outcome != base:
            alone = base == 'healthy' and not mixer.net and cards_of(vx('point', 'get', mixer.points[base]))
            raise Failed(f'the plain {base} copy should be {base} but is {outcome} ({why}): not starting' + QUARANTINED * bool(alone))


def stop(*_):
    for sign in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sign, signal.SIG_IGN)      # the cleaning up is not interrupted
    Asked.stop = True
    if not Asked.quiet:
        raise Stopped


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('pair', 'run'):
        command = commands.add_parser(name)
        command.add_argument('--healthy', required=True, help='the healthy point, by id or name')
        command.add_argument('--sick', required=True, help='the sick point, by id or name')
        command.add_argument('--net', help=NET_HELP)
        command.add_argument('--cache', default='/var/tmp/splinter-memory', help='where memories are kept')
        command.add_argument('--name', default='splinter', help='what the names of machines and disks begin with')
        command.add_argument('--quick', action='store_true', help='does not stand still for copies that are dead: the same answers, sooner')
    commands.choices['pair'].add_argument('--case', required=True)
    commands.choices['pair'].add_argument('--out', default='pair.json')
    commands.choices['run'].add_argument('--health', required=True, help='a Python file with check(copy, limit)')
    commands.choices['run'].add_argument('--parallel', type=int, default=4, help='machines at a time')
    commands.choices['run'].add_argument('--limit', type=float, default=10, help='seconds a health check may take')
    commands.choices['run'].add_argument('--waiting', type=int, help='with --quick: how many silent copies are waited for besides; twice --parallel when not given')
    commands.choices['run'].add_argument('--pair', help='writes pair.json here too, so that `pair` need not run before')
    commands.choices['run'].add_argument('--case', default='case', help='the name of the case in it')
    commands.choices['run'].add_argument('--record', help='a folder for the words that differ and for every copy tried')
    options = parser.parse_args()
    if options.command == 'run' and options.parallel < 1:
        parser.error('--parallel must be 1 or more')
    if options.command == 'run':
        options.waiting = 0 if not options.quick else 2 * options.parallel if options.waiting is None else max(options.waiting, 0)
    options.tidy = False      # every copy came and went as it should, so no file can come after it

    begins = f'{options.name}-{os.getpid()}-'
    for sign in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sign, stop)
    try:
        clean_after_the_dead(options.name)
        (pair if options.command == 'pair' else run)(options, begins)
        code = 0
    except Failed as failed:
        log(f'virtax_runner: {failed}')
        code = 1
    except Stopped:
        log('virtax_runner: stopped')
        code = 130
    finally:
        cleaned = clean_all(begins, late=not (options.tidy and code == 0))
    return code if cleaned else code or 1


if __name__ == '__main__':
    sys.exit(main())
