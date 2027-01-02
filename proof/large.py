#!/usr/bin/env python3
"""Envoy's fault in a larger machine whose memory is really used: found, proved and healed once, for one size.

usage: proof/run.sh proof/large.py --memory 4096 [--change 32] [--parallel 2] [--minutes 50]     (on a server with our programs)

1. Redis in the machine is filled with random values until all but 512 MiB is used (an eighth, above 4 GB).
2. A point while it is healthy. Then a part of the values is written anew (1/128 of the memory), the bug comes, and a second point.
3. The search and the proof, with the runner and the search of `splinter find`. Not `splinter find` itself: it reads both memories
   whole. Here they go from virtax to the disk in pieces, and the runner is given the files.
4. `splinter heal`. When it gives up because a machine of this size takes longer than it waits, the same heal with longer waits.
The last line says everything as JSON, also when it failed: then `stopped` names the step. It ends with 3 when the size does not fit here."""
import argparse
import json
import mmap
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for folder in ('search', 'mixed', 'heal', 'envoy'):
    sys.path.insert(1, os.path.join(ROOT, folder))
import safe_heal  # noqa: E402
from envoy_machine import health, make, tool, trigger  # noqa: E402
from find import Runner, RunnerEnded, find  # noqa: E402
from splinter_mix import DIRECTORY, Failed, differing, end, vx  # noqa: E402
from virtax_runner import TidyCopy, load_check  # noqa: E402

CHECK = os.path.join(ROOT, 'envoy', 'health_envoy.py')
RUNNER = os.path.join(ROOT, 'mixed', 'virtax_runner.py')
MIB = 1 << 20
VALUE = 1048000      # a little less than 1 MiB, so that Redis keeps each value in 1 MiB
WAIT = 600           # seconds that a step with the whole memory may take here
LATER = 20
STOPS = [getattr(signal, name) for name in ('SIGINT', 'SIGTERM', 'SIGHUP') if hasattr(signal, name)]
# Writes the values whose numbers are in $1, and says how many Redis took. ORDER is "set fill:$n" or "setrange fill:$n 0".
WRITE = r'''good=0
for n in $1; do
    said=$(head -c %d /dev/urandom | redis-cli -x ORDER)
    case $said in OK | %d) good=$((good + 1)) ;; esac
done
echo $good''' % (VALUE, VALUE)
# The values from $1 to before $2.
DIGEST = 'for ((n = $1; n < $2; n++)); do redis-cli get fill:$n; done | sha256sum'
started = time.monotonic()


class Late(Exception):
    """The time for this test is over."""


def say(*words):
    print(f'{time.monotonic() - started:4.0f} s ', *words, flush=True)


def sizes(memory, change=None):
    """How many values of 1 MiB fill a machine of `memory` MiB, and how many of them change between the points."""
    fill = max(0, memory - max(512, memory // 8))
    return fill, min(fill, memory // 128 if change is None else change)


def spread(fill, change):
    """Which values change: some from everywhere, not the first ones."""
    return [n * fill // change for n in range(change)]


def inside(machine, script, *words, wait=120):
    """What a bash script says inside the machine."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'bash', '-c', script, 'bash', *map(str, words)],
                             capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        raise Failed(f'the machine did not answer within {wait} s') from None
    if ran.returncode:
        raise Failed(f'in the machine: {(ran.stderr + ran.stdout).strip()[-300:]}')
    return ran.stdout.strip()


def write(machine, numbers, order, at_once=64):
    """Random values into Redis, past Envoy."""
    for at in range(0, len(numbers), at_once):
        some = numbers[at:at + at_once]
        said = inside(machine, WRITE.replace('ORDER', order), ' '.join(map(str, some)))
        if said != str(len(some)):
            raise Failed(f'Redis took {said} of {len(some)} values')


def digest(machine, fill, at_once=512):
    """What the values are now, as checksums."""
    return [inside(machine, DIGEST, at, min(at + at_once, fill), wait=WAIT) for at in range(0, fill, at_once)]


def capture(machine, name):
    """splinter_mix.capture, which waits a minute at most, with more time."""
    point = vx('machine', 'capture', machine, '--name', name, wait=WAIT)['id']
    vx('point', 'wait', point, wait=WAIT)
    return point


class Patient(TidyCopy):
    """A copy that may take long to start: virtax writes its whole memory to a file first."""

    def __init__(self, *given, **named):
        super().__init__(*given, **{**named, 'wait': WAIT})


def sparse(source, target):
    """Copies a memory in pieces of 1 MiB and leaves out what is zero."""
    with open(source, 'rb') as read, open(target, 'wb') as file:
        while piece := read.read(MIB):
            if piece.count(0) == len(piece):
                file.seek(len(piece), os.SEEK_CUR)
            else:
                file.write(piece)
        file.truncate(read.tell())


def on_disk(path):
    return os.stat(path).st_blocks * 512


def keep(point, name, target):
    """Writes the memory of a point to the file `target`. Gives the seconds until virtax had written its own file."""
    began = time.monotonic()
    with Patient(point, name, keep=True) as copy:
        if copy.done is None:
            raise Failed(f'the memory of {point} was not kept: {copy.why}')
        took = time.monotonic() - began
        sparse(copy._file('mem'), target + '.part')
    os.rename(target + '.part', target)
    return round(took, 1)


class Room:
    """virtax writes a memory to /run, which Linux lets hold a part of the server's memory only. It gets more for the time of the test."""

    def __init__(self, memory):
        os.makedirs(DIRECTORY, mode=0o700, exist_ok=True)
        self.place = subprocess.run(['findmnt', '-no', 'TARGET', '-T', DIRECTORY], capture_output=True, text=True, check=True).stdout.strip()
        has = os.statvfs(self.place)
        self.before, free, needs = has.f_blocks * has.f_frsize, has.f_bavail * has.f_frsize, (memory + 256) * MIB
        self.more = free < needs
        say(f'{self.place} has {free // MIB} MiB free' + f': it is made {(needs - free) // MIB} MiB larger for this test' * self.more)
        if self.more:
            self.size(self.before + needs - free)

    def size(self, size):
        subprocess.run(['mount', '-o', f'remount,size={size}', self.place], check=True)

    def back(self):
        if self.more:
            self.size(self.before)


def meminfo(text, name):
    return next(int(line.split()[1]) // 1024 for line in text.splitlines() if line.startswith(name + ':'))


class TooLarge(Failed):
    """A machine of this size does not fit on this server."""


def members(answer):
    """The workers in what `vx node list` says, wherever they are in it."""
    if isinstance(answer, dict):
        if 'memoryTotal' in answer:
            return [answer]
        answer = list(answer.values())
    return [found for one in answer for found in members(one)] if isinstance(answer, list) else []


def may_give(total):
    """How many MiB virtax may still give to machines here. It gives all of the server's memory, times its overcommit, which is 1
    for one server that puts no memory away. What it does not say is taken as 1 and as nothing given."""
    here = members(vx('node', 'list'))
    here = here[0] if len(here) == 1 else {}
    times = here.get('overcommit', 1)
    total = here['memoryTotal'] // MIB if here else total
    return 1 << 40 if times == 'disabled' else int(total * times) - here.get('memoryGiven', 0) // MIB


def copies_at_once(memory, change, give, free, processors):
    """How many copies fit beside the machine, half the processors at most. 0 when none does.

    virtax counts each machine with its whole memory, copies too, and the memory under them once: that of the points. So one copy
    needs three times the memory (a sixteenth more here, for what changes). On GitHub's server of 15.6 GiB it refused the second
    copy of 4 GiB, as 12 were given. Besides, the memory must be free: the points, as much again for a copy, and our own Python,
    which needs about 30 MiB for each MiB that changed. A copy that runs writes to little of its memory: 512 MiB are allowed."""
    given = (give - 2 * memory - memory // 16) // memory
    fits = 1 + (free - 2 * memory - 30 * change - 1280) // 512
    return int(max(0, min(given, fits, max(1, processors // 2))))


def server(memory, change, folder, wanted=None):
    """What the server has, and how many copies run at once. Refuses a size that cannot fit, before anything is made."""
    with open('/proc/meminfo') as file:
        said = file.read()
    total, free, disk = meminfo(said, 'MemTotal'), meminfo(said, 'MemAvailable'), shutil.disk_usage(folder).free // MIB
    give = may_give(total)
    say(f'the server: {os.cpu_count()} processors, {total} MiB of memory, {free} free, virtax may give {give}, {disk} MiB of disk free')
    copies = copies_at_once(memory, change, give, free, os.cpu_count())
    if copies < 1:
        raise TooLarge(f'a machine of {memory} MiB with one copy does not fit here: virtax must be able to give {3 * memory + memory // 16} MiB '
                       f'and may give {give}, and {2 * memory + 30 * change + 1280} MiB must be free and {free} are')
    if disk < 3.5 * memory + 2048:
        raise TooLarge(f'a machine of {memory} MiB does not fit here: {3.5 * memory + 2048:.0f} MiB of disk must be free and {disk} are')
    if wanted and wanted > copies:
        raise TooLarge(f'{wanted} copies of {memory} MiB at once do not fit here: {copies} do')
    say(f'{wanted or copies} copies at once')
    return {'server_processors': os.cpu_count(), 'server_memory_mib': total, 'server_free_mib': free, 'server_disk_free_mib': disk,
            'copies_at_once': wanted or copies}


class Timed(Runner):
    """A runner that remembers how long each machine took, from its start to the answer of the health check."""
    times = ()

    def ask(self, question):
        answer = super().ask(question)
        if 'take' in question and answer.get('ms'):
            self.times = (*self.times, answer['ms'])
        return answer


class Test:
    def __init__(self, options):
        self.options, self.step, self.runner = options, 'start', None
        self.fill, self.change = sizes(options.memory, options.change)
        self.seen = {'memory_mib': options.memory, 'filled_mib': self.fill * VALUE // MIB, 'changed_mib': self.change * VALUE // MIB,
                     'found': False, 'healed': False}

    def at(self, step):
        self.step = step
        say(f'-- {step}')
        return time.monotonic()

    def took(self, name, began):
        self.seen[name] = round(time.monotonic() - began, 1)

    def late(self, *_):
        if self.runner:
            self.runner.process.terminate()      # it removes its copies, and every question that waits ends
        raise Late(f'stopped after {(time.monotonic() - started) / 60:.0f} minutes, of {self.options.minutes} it may take')

    def run(self):
        folder, machine, points, room = tempfile.mkdtemp(dir='/var/tmp', prefix='large-'), None, [], None
        try:
            self.step = 'does it fit'
            self.seen.update(server(self.options.memory, self.change, folder, self.options.parallel))
            room = Room(self.options.memory)
            self.at('the machine')
            machine = make('large', memory=f'{self.options.memory}M')
            self.fill_it(machine)
            self.pair(machine, points)
            self.search(points, folder)
            shutil.rmtree(folder, ignore_errors=True)      # the disk is needed again by the heal
            self.heal(machine)
        finally:
            signal.alarm(0)
            for sign in STOPS:
                signal.signal(sign, signal.SIG_IGN)      # the cleaning up is not interrupted
            shutil.rmtree(folder, ignore_errors=True)
            for what, *order in [(end, machine)] * bool(machine) + [(vx, 'point', 'remove', point) for point in points] + [(room.back,)] * bool(room):
                try:
                    what(*order)
                except (Failed, OSError, subprocess.SubprocessError) as failed:
                    say(f'cleaning up: {failed}')
                    self.seen.setdefault('left', []).append(str(failed))

    def fill_it(self, machine):
        began = self.at(f'{self.fill} random values of 1 MiB into Redis')
        write(machine, list(range(self.fill)), 'set fill:$n')
        self.took('fill_s', began)
        self.seen['machine_free_mib'] = meminfo(inside(machine, 'cat /proc/meminfo'), 'MemAvailable')
        if health(machine)[0] != 'healthy':
            raise Failed('the filled machine is not healthy')
        say(f'{self.seen["machine_free_mib"]} MiB are free in the machine')
        tool(machine, 'set', 'before', 'kept')
        self.programs = tool(machine, 'ids')

    def pair(self, machine, points):
        disk = shutil.disk_usage('/var/lib').free
        began = self.at('the healthy point')
        points.append(capture(machine, 'large-healthy'))
        self.took('healthy_point_s', began)
        self.at(f'{self.change} of the values are written anew, and the bug comes')
        write(machine, spread(self.fill, self.change), 'setrange fill:$n 0')
        trigger(machine)
        time.sleep(1)
        if health(machine)[0] != 'sick':
            raise Failed('the bug did not come')
        began = self.at('the sick point')
        points.append(capture(machine, 'large-sick'))
        self.took('sick_point_s', began)
        self.seen['points_disk_mib'] = (disk - shutil.disk_usage('/var/lib').free) // MIB
        self.values = digest(machine, self.fill)
        for n in range(LATER):
            tool(machine, 'set', f'later{n}', f'new{n}')

    def search(self, points, folder):
        began = self.at('both memories')
        files = [f'{folder}/{point}.mem' for point in points]      # where the runner looks for them
        self.seen['keep_s'] = [keep(point, f'large-memory-{n}', file) for n, (point, file) in enumerate(zip(points, files))]
        self.took('memories_s', began)
        self.seen['pair_disk_mib'] = sum(map(on_disk, files)) // MIB
        began = self.at('compare')
        with open(files[0], 'rb') as one, open(files[1], 'rb') as other, \
                mmap.mmap(one.fileno(), 0, access=mmap.ACCESS_READ) as healthy, mmap.mmap(other.fileno(), 0, access=mmap.ACCESS_READ) as sick:
            pages = differing(healthy, sick)
        self.took('compare_s', began)
        self.seen.update(pages=len(pages), words=sum(map(len, pages.values())))
        began = self.at('search and proof')
        pair = {'case': 'envoy', 'pages': [{'at': at, 'words': words} for at, words in pages.items()]}
        try:
            self.runner = Timed([sys.executable, RUNNER, 'run', '--healthy', points[0], '--sick', points[1], '--cache', folder,
                                 '--health', CHECK, '--parallel', str(self.seen['copies_at_once']), '--limit', '5'])
            certificate = find(pair, self.runner, say, self.options.most)
        finally:
            runner, self.runner = self.runner, None
            self.took('search_s', began)
            if runner:
                times = sorted(runner.times)
                self.seen.update(machines=len(times), machine_ms=times[len(times) // 2] if times else None)
                try:
                    runner.end()
                except OSError:      # it is gone already
                    runner.process.wait(120)
        say(json.dumps({key: certificate[key] for key in ('verdict', 'words', 'trials', 'void', 'proof')}))
        self.seen.update(proof=certificate['proof'], void=certificate['void'], found_words=len(certificate['words']))
        if certificate['verdict'] != 'found':
            raise Failed(f'the search says {certificate["verdict"]}')
        self.seen['found'] = True
        self.certificate = certificate

    def heal(self, machine):
        began = self.at('heal')
        with tempfile.TemporaryDirectory() as folder:
            with open(f'{folder}/certificate.json', 'w') as file:
                json.dump(self.certificate, file)
            ran = subprocess.run([sys.executable, os.path.join(ROOT, 'splinter'), 'heal', machine, '--certificate', f'{folder}/certificate.json',
                                  '--health', CHECK, '--limit', '5', '--undo', f'{folder}/undo.json'], stdout=subprocess.PIPE, text=True)
            say('splinter heal:', ran.stdout.strip())
            done = last_json(ran.stdout)
            waits = 'as they are in splinter heal'
            if ran.returncode and health(machine)[0] == 'sick' and not os.path.exists(f'{folder}/undo.json'):
                waits = f'longer, {WAIT} s at most, only in this test'
                self.seen['why_not_as_it_is'] = done.get('why', 'no answer')
                done = self.slow_heal(machine, f'{folder}/undo.json')
                say('the same with longer waits:', json.dumps(done))
        self.took('heal_s', began)
        self.seen['held_ms'] = round(done.get('held_us', 0) / 1000, 1)
        if not done.get('healed'):
            raise Failed(f'not healed: {done.get("why", "no answer")}')
        self.step = 'after the heal'
        kept = sum(tool(machine, 'get', f'later{n}') == f'new{n}' for n in range(LATER))
        for what, good in (('it serves', all(health(machine)[0] == 'healthy' for _ in range(5))),
                           ('the client that was connected all along still is', tool(machine, 'held', 'PING') == '+PONG'),
                           (f'values stored after the healthy point are there: {kept} of {LATER}', kept == LATER and tool(machine, 'get', 'before') == 'kept'),
                           ('no program was started again', tool(machine, 'ids') == self.programs),
                           (f'the {self.fill} values that fill it are what they were before the heal', digest(machine, self.fill) == self.values)):
            say('ok  ' if good else 'FAIL', what)
            if not good:
                raise Failed(f'not so: {what}')
        self.seen.update(healed=True, healed_with_waits=waits)

    def slow_heal(self, machine, undo):
        """heal/safe_heal.py itself. Only the time it waits for a point and for a copy is longer."""
        safe_heal.TidyCopy, safe_heal.capture = Patient, capture
        words = [(word['at'], word['sick'], word['healthy']) for word in self.certificate['words']]
        name = f'splinter-heal-{os.getpid()}-'
        options = safe_heal.options_of([machine, '--words', '-', '--health', CHECK, '--undo', undo, '--limit', '5'])
        try:
            return safe_heal.safe_heal(machine, words, load_check(CHECK), options, name)
        except (safe_heal.Refused, Failed) as wrong:
            return {'healed': False, 'why': str(wrong)}
        finally:
            safe_heal.tidy(name)


def last_json(text):
    """The last line that is a JSON object, or {}."""
    for line in reversed(text.splitlines()):
        if line.startswith('{'):
            return json.loads(line)
    return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--memory', type=int, required=True, help='MiB')
    parser.add_argument('--change', type=int, help='how many MiB change between the points (default: 1/128 of the memory)')
    parser.add_argument('--parallel', type=int, help='copies at a time (default: what fits, half the processors at most)')
    parser.add_argument('--most', type=int, default=4000, help='machines to try before it gives up')
    parser.add_argument('--minutes', type=int, default=50, help='it stops itself after so many, and says where it was')
    test = Test(parser.parse_args())
    for sign in (signal.SIGALRM, *STOPS):      # so that everything is put back then too
        signal.signal(sign, test.late)
    signal.alarm(test.options.minutes * 60)
    try:
        test.run()
    except (Failed, Late, RunnerEnded, OSError, subprocess.SubprocessError) as wrong:
        test.seen.update(stopped=test.step, why=str(wrong))
        say(f'FAIL {test.step}: {wrong}')
        test.seen['too_large'] = isinstance(wrong, TooLarge)
    test.seen['minutes'] = round((time.monotonic() - started) / 60, 1)
    print('LARGE ' + json.dumps(test.seen), flush=True)
    if test.seen.get('too_large'):
        return 3
    return 0 if test.seen['healed'] and 'left' not in test.seen else 1


if __name__ == '__main__':
    sys.exit(main())
