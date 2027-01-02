#!/usr/bin/env python3
"""Finds and heals a fault in a machine with a network card, while a neighbour writes down who talks to it.

usage: sudo -E env PATH=$PATH python3 mixed/test_quarantine.py [--control]     (after: . ~/splinter.env)

The machine prints a text from its memory and calls its neighbour several times a second. Its copies go on with both.
The neighbour must hear the machine and nobody else. With --control the copies are put on the network of the machine,
and may send nothing out of it. The neighbour must hear them then, or the test could not notice a copy that gets out."""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter

from splinter_mix import Failed, capture, disk_from, end, vx, waited

HERE = os.path.dirname(os.path.abspath(__file__))
SPLINTER, RUNNER = os.path.join(HERE, '..', 'splinter'), os.path.join(HERE, 'virtax_runner.py')
CHECK = os.path.join(HERE, 'health_planted.py')
IMAGE = 'docker.io/library/busybox:1.37'
NEIGHBOUR = '''exec tcpsvd -c 200 0.0.0.0 7000 sh -c 'read -r -t 2 said; echo "${TCPREMOTEADDR%:*} $said" >> /dev/shm/heard' '''
PROGRAM = '''id=$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \\n')
printf "FLAG$id....AAAAAAAA" > /dev/shm/f
while :; do (echo "$id" | timeout 1 nc {neighbour} 7000 &); usleep 200000; done >/dev/null 2>&1 &
while :; do cat /dev/shm/f; echo; usleep 200000; done'''
SET = 'printf {0} | dd of=/dev/shm/f bs=8 seek=3 conv=notrunc 2>/dev/null'
NEEDY = '''import subprocess
def check(copy, limit):
    asked = subprocess.run(['vx', 'machine', 'exec', copy.id, '--', 'sh', '-c', 'echo check | timeout 2 nc {neighbour} 7000'], capture_output=True)
    return ('sick' if asked.returncode else 'healthy'), ''
'''
KINDS = ('machine', 'disk', 'point', 'network')
NAME = f'quarantine-test{os.getpid()}-'
failures = []
started = time.monotonic()


def report(what, good, more=''):
    print('ok  ' if good else 'FAIL', f'{time.monotonic() - started:4.0f} s ', what, more, flush=True)
    if not good:
        failures.append(what)


def everything():
    """The name of each machine, disk, point and network, by its id."""
    return {one['id']: one.get('name') or '' for what in KINDS for one in vx(what, 'list')[what + 's']}


def cards(machine):
    return [device for device in machine['shape']['devices'] if device['kind'] == 'net']


def make(name, network, program, *more):
    """A machine on this network, and its address there."""
    machine = vx('machine', 'create', disk_from(IMAGE, NAME + name), '--name', NAME + name, '--cpus', '1', '--memory', '256M',
                 '--net', f'eth0={network}', *more, '--wait', '--', 'sh', '-c', program)['id']
    return machine, cards(vx('machine', 'get', machine))[0]['address']


def heard(neighbour):
    """How often the neighbour was called from each address."""
    ran = subprocess.run(['vx', 'machine', 'exec', neighbour, '--', 'sh', '-c', 'touch /dev/shm/heard; cat /dev/shm/heard'],
                         capture_output=True, text=True, timeout=30)
    if ran.returncode:
        raise Failed(f'the neighbour cannot be asked: {ran.stderr.strip()[-200:]}')
    return Counter(line.split()[0] for line in ran.stdout.splitlines())


def put(machine, letter):
    vx('machine', 'exec', machine, '--', 'sh', '-c', SET.format(letter * 8))


class Watch:
    """Writes down the cards of every copy it sees, until it is stopped."""

    def __init__(self):
        self.copies, self.stopped = {}, threading.Event()
        self.thread = threading.Thread(target=self._look, daemon=True)
        self.thread.start()

    def _look(self):
        while not self.stopped.wait(0.1):
            try:
                seen = vx('machine', 'list')['machines']
            except Failed:
                continue
            self.copies.update({one['id']: cards(one) for one in seen if (one.get('name') or '').startswith('splinter-')})

    def end(self):
        self.stopped.set()
        self.thread.join()
        return self.copies


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--control', action='store_true', help='put the copies on the network of the machine')
    options = parser.parse_args()
    before = everything()
    try:
        network = vx('network', 'create', '--name', NAME + 'real')['id']
        neighbour, address = make('neighbour', network, NEIGHBOUR)
        # A copy on the network of the machine has the machine's egress.
        more = ['--egress', 'eth0=none'] if options.control else []
        machine, own = make('machine', network, PROGRAM.replace('{neighbour}', address), *more)
        report('the neighbour hears the machine', waited(lambda: heard(neighbour)[own] > 2, 20))
        points = [capture(machine, NAME + 'healthy')]
        put(machine, 'B')
        time.sleep(1)
        points.append(capture(machine, NAME + 'sick'))
        with tempfile.TemporaryDirectory(dir='/var/tmp') as folder:
            if options.control:
                control(points, network, neighbour, own, folder)
            else:
                test(machine, points, network, neighbour, address, own, folder)
    finally:
        remove_ours()
    left = [name for one, name in everything().items() if one not in before]
    report('nothing is left: no machine, disk, point or network', not left, left or '')
    print(f'{len(failures)} failed: {failures}' if failures else 'all good', f'in {time.monotonic() - started:.0f} s')
    return bool(failures)


def remove_ours():
    """Removes what this test made, by name. Networks go last: a machine keeps its network."""
    for what in KINDS:
        for one in vx(what, 'list')[what + 's']:
            if (one.get('name') or '').startswith(NAME):
                end(one['id']) if what == 'machine' else vx(what, 'remove', one['id'])


def control(points, network, neighbour, own, folder):
    """Plain copies, as the search makes them and for as long, on the network of the machine."""
    questions = ''.join(json.dumps({'id': n, 'base': 'sick', 'take': []}) + '\n' for n in range(8))
    ran = subprocess.run([sys.executable, RUNNER, 'run', '--healthy', points[0], '--sick', points[1], '--health', CHECK,
                          '--cache', folder, '--net', network],
                         input=questions, stdout=subprocess.PIPE, text=True, timeout=300)
    answers = [json.loads(line) for line in ran.stdout.splitlines()][1:]
    report('the copies ran', ran.returncode == 0 and [answer['outcome'] for answer in answers] == ['sick'] * 8, answers)
    calls = heard(neighbour)
    strangers = {address: times for address, times in calls.items() if address != own}
    report('control: on the network of the machine the neighbour hears the copies, also with egress none', strangers,
           f'{sum(strangers.values())} calls from {len(strangers)} strangers, {calls[own]} from the machine')


def test(machine, points, network, neighbour, address, own, folder):
    paper, known = f'{folder}/certificate.json', everything()

    def left():
        return [name for one, name in everything().items() if one not in known]
    find = [sys.executable, SPLINTER, 'find', *points, '--health', CHECK, '--case', 'quarantine', '--out', paper, '--limit', '5']
    heal = [sys.executable, SPLINTER, 'heal', machine, '--certificate', paper, '--health', CHECK, '--undo', f'{folder}/undo.json']

    watch = Watch()
    found = subprocess.run(find).returncode == 0
    words = []
    if found:
        with open(paper) as file:
            words = json.load(file)['words']
    report('find: the planted word', [(word['sick'], word['healthy']) for word in words] == [('42' * 8, '41' * 8)], words)
    report('find leaves nothing', not left(), left() or '')
    called = heard(neighbour)[own]
    report('heal: the running machine is healthy', found and subprocess.run(heal).returncode == 0)
    report('heal leaves nothing', not left(), left() or '')
    copies = watch.end()
    nets = [(card['network'], card['egress']) for its in copies.values() for card in its]
    report('every copy had one card, on a network of its own, with no way out',
           copies and len({net for net, _ in nets}) == len(nets) == len(copies) and network not in dict(nets) and not any(out for _, out in nets),
           f'{len(copies)} copies seen')
    report('the neighbour still hears the machine', waited(lambda: heard(neighbour)[own] > called, 10))

    needy = f'{folder}/needy.py'
    with open(needy, 'w') as file:
        file.write(NEEDY.replace('{neighbour}', address))
    ran = subprocess.run([sys.executable, RUNNER, 'run', '--healthy', points[0], '--sick', points[1], '--health', needy, '--cache', folder],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    report('a check that needs the neighbour: it does not start, and says why', ran.returncode == 1 and 'need a neighbour?' in ran.stderr,
           ran.stderr.strip()[-250:])

    interrupted('find, while it reads the memories', find, r'splinter-\d+-+memory', left)
    interrupted('find, while it searches', find, r'splinter-\d+-\d+-', left)
    if found:
        put(machine, 'B')
        os.remove(f'{folder}/undo.json')
        interrupted('heal, while it practises', heal, r'splinter-heal-\d+-', left)

    calls = heard(neighbour)
    report('the neighbour heard the machine and nobody else', set(calls) == {own}, dict(calls))


def interrupted(what, order, name, left):
    """Ctrl-C, which reaches all programs of the order, once a network with such a name is there."""
    running = subprocess.Popen(order, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    there = waited(lambda: [one for one in vx('network', 'list')['networks'] if re.match(name, one.get('name') or '')], 60)
    time.sleep(0.3)
    os.killpg(running.pid, signal.SIGINT)
    code = running.wait(90)
    gone = waited(lambda: not left(), 20)
    report(f'Ctrl-C in {what}: nothing is left', there and code and gone, left() or '')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit(f'test_quarantine: {failed}')
