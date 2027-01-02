#!/usr/bin/env python3
"""Heal against restart, measured. One Envoy machine gets its real bug (issue 50320) again and again, and each time another way back is taken.

search           a point of the sick machine, `splinter find`, `splinter heal`
certificate      the same bug once more in the same process: `splinter heal` with the certificate that is there, no search
restart Envoy    Envoy alone is ended and started again inside the machine. Redis is another program and goes on, so it keeps its values by design
old certificate  the same bug after that restart: Envoy is another process now, and its memory is elsewhere
new machine      a new machine from the point that was taken while all was well
restart machine  the machine is stopped and started: Envoy, Redis and Linux

The clock starts when the machine is known to be sick, for all of them. Nobody has to notice or decide anything.
The health check is the same for all. The client runs inside the machine and holds one connection through Envoy. When that
ends it opens another one. So the time it needs is the shortest a client can need.
The first two and the new machine need a point from when all was well. What that one took is printed, and is in no other number.
Redis keeps nothing on the disk here, as in many caches. One that does would keep more in a restart of the machine.

usage: proof/run.sh proof/restart.py [FOLDER] [--times 3] [--search 18] [--out restart.json]     (needs virtax's programs with our changes)

--times   how often each way is measured. The search is done once
--search  minutes after which the search is stopped
It fails when something could not be measured, also when what answered after a restart cannot be shown to be new, and when a heal did not
end in a healthy machine with all its values and the client's connection. A heal that is refused and then done when asked again counts as
healed, and its row says so. The old certificate after a restart is no heal that is expected."""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[1:1] = [os.path.join(ROOT, 'envoy'), os.path.join(ROOT, 'mixed')]
CHECK = os.path.join(ROOT, 'envoy', 'health_envoy.py')
VALUES = 20
HEALS = ('search', 'certificate')
RESTARTS = ('restart Envoy', 'new machine', 'restart machine')
OLD = 'old certificate'
WAYS = (*HEALS, 'restart Envoy', OLD, 'new machine', 'restart machine')
NAMES = {'certificate': 'certificate, no search (same process only)', OLD: 'the same certificate after a restart of Envoy'}
began = time.monotonic()
missing = []

# In the machine: each line that comes in is one question. Answers "CONNECTION NUMBER", or "CONNECTION -" when there was none.
ASK = r'''trap '' PIPE
exec 2>/dev/null
up= opened=0
while IFS= read -r _; do
  new= line=
  [ "$up" ] || { exec 3<>"/dev/tcp/127.0.0.1/$0" && up=1 new=1; }
  if [ "$up" ] && printf 'INCR client\r\n' >&3 && IFS= read -r -t 2 line <&3; then
    [ ! "$new" ] || opened=$((opened + 1))
    line=${line%$'\r'}
    echo "$opened ${line#:}"
  else
    [ ! "$up" ] || exec 3>&-
    up=
    echo "$opened -"
  fi
done'''


# In the machine: what /proc says of each Envoy and Redis that runs, and how long its Linux has run.
SEEN = r'''for p in /proc/[0-9]*; do
  IFS= read -r name 2>/dev/null <"$p/comm" && case $name in envoy | redis-server) cat "$p/stat" ;; esac
done
echo "up $(cat /proc/uptime)"'''


def say(*words):
    print(f'{time.monotonic() - began:5.0f} s ', *words, flush=True)


class Client(threading.Thread):
    """Adds one to a number in Redis, waits for the answer, rests 20 ms and asks again. The clock is the server's."""
    def __init__(self, command, before=None, rest=0.02):
        super().__init__(daemon=True)
        self.rest, self.stop, self.gone, self.lock = rest, False, False, threading.Lock()
        self.opened = self.answers = 0
        # A client that goes on for another one goes on from that one's last answer.
        self.last, self.number = (before.last, before.number) if before else (time.monotonic(), 0)
        self.mark()
        self.asks = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.start()

    def mark(self):
        """What is counted begins here."""
        with self.lock:
            self.was, self.missed, self.longest, self.back = self.opened, 0, 0, 0

    def run(self):
        try:
            while not self.stop:
                self.asks.stdin.write('\n')
                said = self.asks.stdout.readline().split()
                if len(said) != 2:
                    break
                with self.lock:
                    self.heard(int(said[0]), said[1], time.monotonic())
                time.sleep(self.rest)
        except (OSError, ValueError):
            pass
        self.gone = True

    def heard(self, opened, number, now):
        if not number.isdigit():
            self.missed += 1
            return
        number = int(number)
        if number <= self.number:      # Redis counts from an earlier number again: what it had answered since is undone
            self.back = self.number + 1 - number
        self.longest = max(self.longest, now - self.last)
        self.opened, self.number, self.last = opened, number, now
        self.answers += 1

    def answered(self, since, wait=20):
        """Waits for an answer to a question of after `since`."""
        until = time.monotonic() + wait
        while time.monotonic() < until and not self.gone:
            if self.answers and self.last > since:
                return True
            time.sleep(0.01)
        return False

    def end(self):
        self.stop = True
        self.asks.terminate()
        self.asks.wait(30)
        self.join(30)


def client_of(machine, before=None):
    return Client(['vx', 'machine', 'exec', machine, '--input', '--', 'bash', '-c', ASK, '11001'], before)


class Healthy(threading.Thread):
    """Asks for the health of a machine until it is good, and keeps when that was."""
    def __init__(self, machine, start, pause=0.1):
        super().__init__(daemon=True)
        self.machine, self.begin, self.pause, self.stop, self.after = machine, start, pause, False, None
        self.start()

    def run(self):
        from envoy_machine import health
        while not self.stop:
            if health(self.machine, 5)[0] == 'healthy':
                self.after = time.monotonic() - self.begin
                return
            time.sleep(self.pause)

    def seconds(self, wait=30):
        self.join(wait)
        self.stop = True
        return self.after


def running(said):
    """From what SEEN says: {program: [(process id, start)]} and the time now, both in seconds since the machine's Linux started."""
    found, now = {'envoy': [], 'redis-server': []}, None
    for line in said.splitlines():
        if line.startswith('up '):
            now = float(line.split()[1])
        elif ')' in line:      # the 22nd field is the start, in hundredths of a second
            head, rest = line.rsplit(')', 1)
            number, name = head.split(' (', 1)
            found[name].append((int(number), int(rest.split()[19]) / 100))
    return found, now


def programs(machine):
    """The same of a machine, and when it was asked: (found, now, host's clock before, and after)."""
    before = time.monotonic()
    said = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'bash', '-c', SEEN], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20).stdout
    return *running(said), before, time.monotonic()


def new_envoy(old, seen, answered):
    """How many seconds the Envoy that runs now had been there, at the least, when the answer came that was counted. Raises when that answer may be an old one's."""
    was, (found, now, before, after) = old[0]['envoy'], seen
    envoys = found['envoy']
    if len(was) != 1 or len(envoys) != 1 or now is None:
        raise RuntimeError(f'void: one Envoy before and one after were expected, not {was} and {envoys}')
    began = envoys[0][1]
    if began <= was[0][1]:
        raise RuntimeError(f'void: the Envoy that runs is not a new one: (process, start) {was[0]} before, {envoys[0]} now')
    # `now` was read in the machine somewhere between `before` and `after`.
    if now - began - (before - answered) < 0:
        raise RuntimeError(f'void: the new Envoy began after the answer that was counted: {envoys[0]}, {now} s')
    return now - began - (after - answered)


def program(order, minutes):
    """Runs ./splinter, and gives how it ended. One that takes too long is asked to stop, and then it removes its copies."""
    ran = subprocess.Popen([sys.executable, os.path.join(ROOT, 'splinter'), *order], start_new_session=True)
    try:
        return ran.wait(minutes * 60)
    except subprocess.TimeoutExpired:
        os.killpg(ran.pid, 2)      # as Ctrl-C does
        ran.wait(180)
        return 'stopped'


class Test:
    def __init__(self, options, folder):
        from envoy_machine import make
        self.options, self.folder = options, folder
        self.rows, self.points, self.orders, self.round = [], [], 0, 0
        self.certificate = os.path.join(folder, 'certificate.json')
        self.machine, self.client = make('restart'), None

    def tool(self, *words, machine=None):
        from envoy_machine import tool
        return tool(machine or self.machine, *words)

    def capture(self, name):
        from splinter_mix import capture
        self.points.append(capture(self.machine, f'restart-{name}'))
        return self.points[-1]

    def begin(self):
        """One client more, a healthy point, and the disk as it must be for a start from it."""
        self.client = client_of(self.machine)
        if not self.client.answered(time.monotonic()):
            raise RuntimeError('the client gets no answer')
        subprocess.run(['vx', 'machine', 'exec', self.machine, '--', 'sync'], check=True, timeout=60)
        time.sleep(1)
        self.client.mark()
        start = time.monotonic()
        self.healthy = self.capture('healthy')
        took = time.monotonic() - start
        self.client.answered(time.monotonic())
        self.standing = {'healthy_point_s': round(took, 2), 'client_waited_ms': round(self.client.longest * 1000)}
        say(f'the healthy point took {took:.2f} s, and the client waited {self.standing["client_waited_ms"]} ms at most meanwhile. A heal and a new machine need it beforehand')

    def fault(self, same_process=False):
        """New values, and then the bug. With `same_process` a machine that a heal left sick stays so, as a restart would make the certificate useless. Two clients are counted, the one of machine/run and ours: three uncounted ones must go for the count to be below zero."""
        from envoy_machine import health
        self.round += 1
        sick = health(self.machine)[0] == 'sick'
        if sick and same_process:
            say('     the bug is still there from the heal before')
            for n in range(VALUES):
                self.tool('set', f'later{n}', f'{self.round}-{n}')      # they can be read only when it is healed
            return self.client.mark()
        if sick or health(self.machine)[0] != 'healthy':      # the way before did not cure it, as the old certificate. Envoy is started again, and that is not counted
            self.tool('restart')
            if Healthy(self.machine, time.monotonic()).seconds() is None or not self.client.answered(time.monotonic()):
                raise RuntimeError(f'the machine is {health(self.machine)} before the bug is set off')
        for n in range(VALUES):
            self.tool('set', f'later{n}', f'{self.round}-{n}')
        if self.kept() != VALUES:
            raise RuntimeError('the values were not stored')
        for words in (('limit', 'false'), ('visit',), ('visit',), ('visit',), ('limit', 'true')):
            self.tool(*words)
            time.sleep(0.5)
        time.sleep(1)
        if health(self.machine)[0] != 'sick':
            raise RuntimeError('the bug did not come')
        self.client.mark()

    def kept(self, machine=None):
        return sum(self.tool('get', f'later{n}', machine=machine) == f'{self.round}-{n}' for n in range(VALUES))

    def row(self, way, healthy, done, client, same, kept, note=''):
        """same: the client has the connection it had before the bug."""
        one = {'way': way, 'healthy_s': None if healthy is None else round(healthy, 2), 'done_s': round(done, 2), 'kept': kept, 'same_connection': same,
               'missed': client.missed, 'longest_ms': round(client.longest * 1000), 'undone': client.back, 'note': note}
        self.rows.append(one)
        say(f'{way}: ' + (f'healthy after {healthy:.2f} s' if healthy is not None else 'NOT healthy') + f', all done after {done:.2f} s. {kept} of {VALUES} values kept. '
            f'The client: {"the same connection" if same else "its connection ended"}, {client.missed} questions without an answer, '
            f'waited {one["longest_ms"]} ms at most, {client.back} of its answers undone. {note}')

    def same(self):
        return not self.client.gone and self.client.opened == self.client.was

    def heal(self):
        """One `splinter heal`. Each has its own undo file: the one of an earlier heal is not written over."""
        self.orders += 1
        return program(['heal', self.machine, '--certificate', self.certificate, '--health', CHECK, '--limit', '5',
                        '--undo', os.path.join(self.folder, f'undo{self.orders}.json')], 5)

    def healed(self, way, start, note='', most=2):
        """Heals, and once more when that was refused, unless `most` is 1. The clock goes on meanwhile."""
        from envoy_machine import health
        looks, asked = Healthy(self.machine, start, 0.3), 1
        ended = self.heal()
        if ended and most > 1:
            asked, ended = 2, self.heal()
        done = time.monotonic() - start
        good = ended == 0 and health(self.machine)[0] == 'healthy'
        after = looks.seconds(5 if good else 0)
        self.client.answered(time.monotonic())
        note += f'asked {asked} times' if asked > 1 else ''
        self.row(way, after if good else None, done, self.client, self.same(), self.kept() if good else None, note)
        if good:
            time.sleep(0.5)
            say('     with two clients connected, this many more are let in (48 is right):', self.tool('room'))
            time.sleep(1)

    def search(self):
        self.fault()
        start = time.monotonic()
        sick = self.capture('sick')
        ended = program(['find', self.healthy, sick, '--health', CHECK, '--case', 'envoy', '--limit', '5', '--out', self.certificate], self.options.search)
        took = time.monotonic() - start
        say(f'the search took {took:.1f} s and ended with {ended}')
        if ended:
            if os.path.exists(self.certificate):
                os.remove(self.certificate)
            return self.row('search', None, took, self.client, self.same(), None, 'no word was found')
        self.healed('search', start, f'{took:.1f} s of it is the search. ')

    def again(self):
        self.fault(same_process=True)
        self.healed('certificate', time.monotonic())

    def restart_envoy(self):
        """The old Envoy is stuck and lets nobody in, so the first new connection that is served is the new one's. That is also proved, after the clock."""
        self.fault()
        old = programs(self.machine)
        start = time.monotonic()
        looks = Healthy(self.machine, start, 0.05)
        away = self.tool('restart')      # it asks each 20 ms whether Envoy serves, so nothing is waited for in vain
        done = time.monotonic() - start
        after = looks.seconds()
        if after is None:
            raise RuntimeError('Envoy does not serve after its restart')
        seen = programs(self.machine)
        there = new_envoy(old, seen, start + min(after, done))
        if old[0]['redis-server'] != seen[0]['redis-server']:
            raise RuntimeError(f'void: Redis was started again too: {old[0]}, then {seen[0]}')
        self.client.answered(time.monotonic())
        self.row('restart Envoy', after, done, self.client, self.same(), self.kept(),
                 f'Envoy was away for {away} ms. A new one: (process, start) {old[0]["envoy"][0]}, then {seen[0]["envoy"][0]}, there for {there * 1000:.0f} ms or more at the answer. Redis is the same')

    def after_restart(self):
        """Is the certificate still good when Envoy was started again? Its memory is elsewhere then."""
        self.fault()
        self.healed(OLD, time.monotonic(), most=1)

    def new_machine(self, number):
        """The old machine goes on meanwhile. Only one of the two may be used after that, and ending the old one is not counted."""
        from splinter_mix import Copy
        self.client.mark()
        start = time.monotonic()
        with Copy(self.healthy, f'restart-new-{number}') as copy:
            if copy.id == self.machine:
                raise RuntimeError('void: this is not a new machine')
            if not copy.running:
                raise RuntimeError(f'the new machine did not start: {copy.why}')
            after = Healthy(copy.id, start, 0.05).seconds()
            done = time.monotonic() - start
            client = client_of(copy.id, self.client)
            try:
                client.answered(start + done)
                self.row('new machine', after, done, client, False, self.kept(copy.id), f'The client has to go to the new machine {copy.id}, from {self.machine}')
            finally:
                client.end()

    def restart_machine(self):
        from splinter_mix import start_id, vx
        self.fault()
        was = start_id(self.machine)
        start = time.monotonic()
        vx('machine', 'stop', self.machine, '--force', '--wait', wait=60)
        vx('machine', 'start', self.machine, '--wait', wait=60)
        after = Healthy(self.machine, start, 0.05).seconds(60)
        done = time.monotonic() - start
        if after is None:
            shown = subprocess.run(['vx', 'machine', 'logs', self.machine], capture_output=True, text=True, errors='replace', timeout=20).stdout
            raise RuntimeError(f'it is {vx("machine", "get", self.machine).get("phase")} and not healthy {done:.0f} s after it was stopped. It said: {shown[-1500:]}')
        now = start_id(self.machine)
        if not was or not now or was == now:
            raise RuntimeError(f'void: the Linux of the machine did not start anew: {was}, then {now}')
        old, self.client = self.client, client_of(self.machine, self.client)
        old.end()
        self.client.answered(start + done)
        self.row('restart machine', after, done, self.client, False, self.kept(), f"The client's program ended too. A new start of Linux: {was}, then {now}")

    def end(self):
        from splinter_mix import Failed, end, vx
        if self.client:
            self.client.end()
        for what in (lambda: end(self.machine), *(lambda point=point: vx('point', 'remove', point) for point in self.points)):
            try:
                what()
            except Failed as failed:
                say(f'cleaning up: {failed}')


def middle(values, form='{:.1f}'):
    """The median, and from where to where."""
    values = [value for value in values if value is not None]
    if not values:
        return '-'
    low, high, half = (form.format(value) for value in (min(values), max(values), statistics.median(values)))
    return half if low == high else f'{half} ({low} to {high})'


def table(rows):
    lines = ['| Way back | Healthy again, of | Seconds until healthy | Seconds until the command was done | Values kept of 20 | Same connection | Questions without an answer | Longest wait of the client, ms | Its answers that were undone |',
             '|' + '---|' * 9]
    for way in WAYS:
        mine = [row for row in rows if row['way'] == way]
        good = [row for row in mine if row['healthy_s'] is not None]
        if mine:
            lines.append(f'| {NAMES.get(way, way)} | {len(good)} of {len(mine)} | {middle([row["healthy_s"] for row in good])} | {middle([row["done_s"] for row in mine])} | '
                         f'{middle([row["kept"] for row in good], "{:.0f}")} | {sum(row["same_connection"] for row in mine)} of {len(mine)} | '
                         f'{middle([row["missed"] for row in mine], "{:.0f}")} | {middle([row["longest_ms"] for row in mine], "{:.0f}")} | {middle([row["undone"] for row in mine], "{:.0f}")} |')
    return lines


def faster(rows):
    """Where a restart is faster than a heal, said as plainly as the rest, and which ways kept the connection."""
    half = {way: statistics.median(times) for way in WAYS if (times := [row['healthy_s'] for row in rows if row['way'] == way and row['healthy_s'] is not None])}
    for heal in HEALS:
        for other in RESTARTS:
            if heal in half and other in half:
                first, last = sorted((heal, other), key=half.get)
                yield f'{first} is faster than {last}: {half[first]:.1f} s against {half[last]:.1f} s'
    for way in WAYS:
        mine = [row for row in rows if row['way'] == way and row['healthy_s'] is not None]
        if mine:
            yield f'{way}: cured, and the client kept its connection {sum(row["same_connection"] for row in mine)} of {len(mine)} times'


def heals(rows, times):
    """(healed, how many there had to be, what was wrong). A heal that was never asked for, as no word was found, is one that did not heal."""
    mine, wrong = [row for row in rows if row['way'] in HEALS], []
    for row in mine:
        if row['healthy_s'] is None:
            wrong.append(f'{row["way"]}: not healed')
        else:
            if row['kept'] != VALUES:
                wrong.append(f'{row["way"]}: {row["kept"]} of {VALUES} values after the heal')
            if not row['same_connection']:
                wrong.append(f"{row['way']}: the client's connection ended")
    asked = 1 + times
    if len(mine) < asked:
        wrong.append(f'{asked - len(mine)} heals have no result')
    return sum(row['healthy_s'] is not None for row in mine), asked, wrong


def measured(what, ask):
    """What cannot be measured is told, and the rest goes on."""
    try:
        return ask()
    except Exception:
        missing.append(what)
        say(f'FAIL {what} could not be measured\n{traceback.format_exc()}')


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder', nargs='?', help='not used: the workflow gives it to every test')
    options.add_argument('--times', type=int, default=3)
    options.add_argument('--search', type=float, default=18)
    options.add_argument('--out')
    options = options.parse_args()
    test = None
    with tempfile.TemporaryDirectory() as folder:
        try:
            test = Test(options, folder)
            test.begin()
            say('a machine with Envoy and Redis, two clients connected, and a healthy point')
            measured('search', test.search)
            for number in range(options.times):
                if os.path.exists(test.certificate):
                    measured(f'certificate {number + 1}', test.again)
            for number in range(options.times):
                measured(f'restart Envoy {number + 1}', test.restart_envoy)
            if os.path.exists(test.certificate):
                measured(OLD, test.after_restart)
            for number in range(options.times):
                measured(f'new machine {number + 1}', lambda: test.new_machine(number))
            for number in range(options.times):
                measured(f'restart machine {number + 1}', test.restart_machine)
        except Exception:
            missing.append('the test')
            say(f'FAIL the test did not come to its end\n{traceback.format_exc()}')
        finally:
            if test:
                test.end()
    rows = test.rows if test else []
    missing.extend(way for way in WAYS if not any(row['way'] == way for row in rows))
    print('\n'.join(['', *table(rows), '', *faster(rows), '']))
    healed, asked, wrong = heals(rows, options.times)
    result = {'rows': rows, 'standing': getattr(test, 'standing', None), 'not measured': missing,
              'healed': healed, 'heals': asked, 'heals wrong': wrong}
    print(json.dumps(result))
    if options.out:
        with open(options.out, 'w') as file:
            json.dump(result, file, indent=1)
    print(f'restart: not measured: {missing}' if missing else 'restart: all measured')
    print(f'restart: healed {healed} of {asked}' + (f'. Wrong: {wrong}' if wrong else ', each with all values and the same connection'))
    return bool(missing or wrong)


if __name__ == '__main__':
    sys.exit(main())
