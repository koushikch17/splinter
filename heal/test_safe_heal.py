#!/usr/bin/env python3
"""Tests safe_heal.py on a machine with a planted value.

usage: sudo -E env PATH=$PATH python3 heal/test_safe_heal.py     (after: . ~/splinter.env)

The machine prints a text from its memory all the time: healthy with AAAAAAAA in it, sick with anything else."""
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

from safe_heal import Live, Refused, options_of, safe_heal, tidy
from splinter_mix import DIRECTORY, WORD, capture, differing, disk_from, end, memory_of, vx, waited
from virtax_runner import ours

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = 'docker.io/library/busybox:1.37'
PROGRAM = '''printf "FLAG$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \\n')....AAAAAAAA" > /dev/shm/f
while :; do cat /dev/shm/f; echo; usleep 100000; done'''
SET = 'printf {0} | dd of=/dev/shm/f bs=8 seek=3 conv=notrunc 2>/dev/null'
HEALTH = '''import sys
sys.path.insert(0, {here!r})
from test_safe_heal import check
'''
NAME = f'safe-test{os.getpid()}-'
failures = []
started = time.monotonic()


def report(what, good, more=''):
    print('ok  ' if good else 'FAIL', f'{time.monotonic() - started:4.0f} s ', what, more, flush=True)
    if not good:
        failures.append(what)


def letters(machine, limit=5):
    """The eight letters that the machine prints now, or None."""
    before = len(machine.lines())
    lines = waited(lambda: (new := machine.lines())[before + 2:] and new, limit) or ['']
    found = re.fullmatch(r'FLAG[0-9a-f]{16}\.{4}([A-Z]{8})', lines[-1].strip())
    return found and found[1]


def check(machine, limit):
    said = letters(machine, limit)
    return ('void', 'it prints nothing') if not said else ('healthy', '') if said == 'A' * 8 else ('sick', '')


def hexed(letter):
    return f'{ord(letter):02x}' * WORD


def main():
    disk = disk_from(IMAGE, NAME)
    machine = vx('machine', 'create', disk, '--name', NAME, '--cpus', '1', '--memory', '256M', '--wait', '--', 'sh', '-c', PROGRAM)['id']
    points = []
    try:
        time.sleep(1)
        points.append(capture(machine, NAME + 'healthy'))
        put(machine, 'B')
        time.sleep(0.5)
        points.append(capture(machine, NAME + 'sick'))
        with tempfile.TemporaryDirectory() as folder:
            test(machine, *points, folder)
    finally:
        end(machine)
        for point in points:
            vx('point', 'remove', point)
        tidy(NAME)
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', f'in {time.monotonic() - started:.0f} s')
    return bool(failures)


def lost_files():
    """The files of mixed machines whose disk is gone."""
    time.sleep(1)
    files = os.listdir(DIRECTORY)
    disks = {disk['id'] for disk in vx('disk', 'list')['disks']}
    return [name for name in files if name.split('.')[0] not in disks]


def put(machine, letter):
    vx('machine', 'exec', machine, '--', 'sh', '-c', SET.format(letter * 8))


def test(machine, healthy, sick, folder):
    live = Live(machine)
    h, s = memory_of(healthy, NAME + 'memory'), memory_of(sick, NAME + 'memory')
    words = [at for page in differing(h, s).values() for at in page]
    own = [at for at in words if at % 4096 == 24 and s[at - 24:at - 20] == b'FLAG' and h[at:at + WORD] == b'A' * 8
           and s[at:at + WORD] == b'B' * 8 and not any(h[at + WORD:(at | 4095) + 1])]
    report('the planted word is found', len(own) == 1, f'{len(words)} words differ')
    at = own[0]
    cure, count = [(at, hexed('B'), hexed('A'))], iter(range(100))

    def run(order, asked=check):
        """What safe_heal did, or why it refused; and what the machine prints then."""
        undo = f'{folder}/undo{next(count)}.json'
        options = options_of([machine, '--words', '-', '--health', '-', '--undo', undo, '--watch', '1'])
        try:
            done = safe_heal(machine, order, asked, options, NAME)
        except Refused as refused:
            done = {'healed': False, 'why': str(refused), 'undo kept': os.path.exists(undo)}
        return done, letters(live)

    # Cures that do not work must never reach the machine.
    done, now = run([(at, hexed('B'), hexed('C'))])
    report('a value that does not cure the copy is not given to the machine', not done['healed'] and now == 'B' * 8 and 'did not cure the copy' in done['why'], done['why'])
    done, now = run([(at, hexed('B'), 'ff' * WORD)])
    report('a value that makes the copy unclear is not given to the machine', not done['healed'] and now == 'B' * 8, done['why'])
    done, now = run(cure, lambda one, limit: ('void', 'cannot tell'))
    report('a check that cannot tell: nothing is done', not done['healed'] and now == 'B' * 8, done['why'])

    # The copy is cured but the machine is not (made up by the check): the heal is taken back.
    seen = []

    def never_live(one, limit):
        if one.id != machine:
            return check(one, limit)
        seen.append(letters(one))
        return 'sick', ''
    done, now = run(cure, never_live)
    report('a machine that stays sick after the heal gets its old value back', not done['healed'] and seen[-1] == 'A' * 8 and now == 'B' * 8 and not done['undo kept'], done['why'])

    # The machine changes the word while its copy is practised on.
    letter = iter('CDEFGHIJKLMN')

    def changing(times):
        left = [times]

        def asked(one, limit):
            answer = check(one, limit)
            if one.id != machine and answer[0] == 'healthy' and left[0]:
                left[0] -= 1
                put(machine, next(letter))
            return answer
        return asked
    done, now = run(cure, changing(100))
    report('a word that changes before every heal: it gives up and writes nothing', not done['healed'] and '3 heals' in done['why'] and now not in (None, 'A' * 8), f'{done["why"]}; it prints {now}')
    done, now = run(cure, changing(1))
    report('a word that changes once: the second try heals', done['healed'] and done['tries'] == 2 and done['changed'] == [at] and now == 'A' * 8, f'{done.get("tries")} tries')
    done, now = run(cure)
    report('a healthy machine is left alone', not done['healed'] and now == 'A' * 8, done['why'])

    # As a command.
    put(machine, 'B')
    order, health, undo = f'{folder}/order.json', f'{folder}/health.py', f'{folder}/undo.json'
    with open(order, 'w') as file:
        json.dump({'machine': machine, 'words': [{'at': at, 'expect': hexed('B'), 'write': hexed('A')}]}, file)
    with open(health, 'w') as file:
        file.write(HEALTH.format(here=HERE))
    command = [sys.executable, f'{HERE}/safe_heal.py', machine, '--words', order, '--health', health, '--undo', undo]
    # Stopped in the middle of the practice: nothing done, nothing left.
    for later in (0, 0.3, 1):
        running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        begins = f'splinter-heal-{running.pid}-'
        there = waited(lambda: ours('machine', [begins]), 20)
        time.sleep(later)
        running.send_signal(signal.SIGTERM)
        code = running.wait(60)
        points = [point for point in vx('point', 'list')['points'] if (point.get('name') or '').startswith(begins)]
        left = [*points, *ours('machine', [begins]), *ours('disk', [begins]), *lost_files()]
        report(f'stopped {later} s after the copy was made: nothing is done and nothing is left',
               bool(there) and code == 130 and letters(live) == 'B' * 8 and not left and not os.path.exists(undo), f'it ended with {code} {left or ""}')
    before = time.monotonic()
    ran = subprocess.run(command, capture_output=True, text=True, timeout=90)
    done = json.loads(ran.stdout or '{}')
    report('the command heals', ran.returncode == 0 and done.get('tries') == 1 and letters(live) == 'A' * 8, f'{time.monotonic() - before:.1f} s in all, the machine was held for {done.get("held_us", 0) / 1000:.1f} ms {ran.stderr.strip()[-200:]}')
    ran = subprocess.run(command, capture_output=True, text=True, timeout=30)
    report('asked again, it says that the heal is done already', ran.returncode == 0 and json.loads(ran.stdout).get('already') and letters(live) == 'A' * 8, ran.stdout.strip())
    vx('machine', 'heal', machine, '--words', undo)
    report('its undo file takes it back', letters(live) == 'B' * 8)
    with open(undo) as file:
        kept = file.read()
    with open(undo, 'w') as file:
        file.write(kept.replace(str(at), str(at + 8)))
    ran = subprocess.run(command, capture_output=True, text=True, timeout=30)
    report('an undo file of another heal is not written over', ran.returncode == 1 and 'is there already' in ran.stderr and letters(live) == 'B' * 8)
    # As when vx was killed after it made the file and before it sent the order.
    with open(undo, 'w') as file:
        file.write(kept)
    ran = subprocess.run(command, capture_output=True, text=True, timeout=90)
    report('the undo file of a heal that was never done is put aside, and it heals', ran.returncode == 0 and os.path.exists(undo + '.unused') and letters(live) == 'A' * 8, ran.stderr.strip()[-200:])

    # Killed outright in the middle of the practice: the next run removes what was left.
    put(machine, 'B')
    os.remove(undo)
    running = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    begins = f'splinter-heal-{running.pid}-'
    there = waited(lambda: ours('machine', [begins]), 20)
    running.kill()
    running.wait()
    time.sleep(1)

    def left():
        return [*ours('machine', [begins]), *ours('disk', [begins]), *[point['id'] for point in vx('point', 'list')['points'] if (point.get('name') or '').startswith(begins)]]
    before = left()
    ran = subprocess.run(command, capture_output=True, text=True, timeout=90)
    report('killed outright: the next run removes its copy, disk and point, and heals', bool(there) and len(before) == 3 and not left() and ran.returncode == 0 and letters(live) == 'A' * 8,
           f'left were {len(before)}, now {len(left())}')


if __name__ == '__main__':
    sys.exit(main())
