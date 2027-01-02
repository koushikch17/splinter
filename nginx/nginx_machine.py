"""A virtax machine with nginx 1.29.8 from its own image, and a limit_conn that stays full after a worker died.

nginx counts the connections of `limit_conn` in memory that its processes share. A worker takes its connections
off the count when they close. A worker that is killed cannot do that, so its connections stay counted although
they are gone, and the new worker goes on with the old count. A reload keeps the memory and the count.
This is known: https://mailman.nginx.org/pipermail/nginx/2012-April/033371.html says that the numbers "will not be
decremented on nginx worker process crash", and that an online upgrade clears them. We know of no ticket for it.

How the two points are taken. One client is connected all the time, and connects again when it is cut off.
- healthy: only that client is connected. The count is 1. nginx removes its entry for a name when the count
  falls to 0, so with nobody connected there would be no entry, and one number could not be the cure.
- sick: 48 more clients came, and the worker was killed with 49 connected. The first client came back and got
  the last of the 50 places. It is the only one connected, and every other client gets 503.
The healthy count is right for the sick machine because one client is connected in both. With another number of
clients connected, the count would be wrong by the difference after the heal. That is why 48 clients come, not 49."""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import Failed, capture, disk_from, vx, waited

IMAGE = 'docker.io/library/nginx:1.29.8'
FIRST = 'until [ -e /srv/go ]; do sleep 0.2; done; exec /srv/run'


def tool(machine, *words, wait=20):
    """Runs machine/tool inside the machine and gives what it said; None when nothing came back."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', '/srv/tool', *words],
                             capture_output=True, text=True, errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def health(machine, wait=20):
    """Three new clients at the same time. healthy: all get 200, and the limit still stops those after the 50th.
    sick: all get 503. In both nginx's master and worker run.
    void: anything else, such as a program that died, a limit that is off, or no answer at all."""
    said = tool(machine, 'check', wait=wait)
    seen = re.fullmatch(r'got (\w+) (\w+) (\w+) limit (\w+) programs (\d+)', said or '')
    if not seen:
        return 'void', 'no answer from the machine'
    if seen[5] != '4':      # two names and two process ids
        return 'void', f'not both programs run: {said}'
    return {('200', '200', '200', 'on'): ('healthy', ''), ('503', '503', '503', 'unasked'): ('sick', '')}.get(seen.groups()[:4], ('void', said))


def make(name='ngx-machine'):
    """A machine that serves, with one client connected, ready to be captured."""
    disk = disk_from(IMAGE, name)
    machine = vx('machine', 'create', disk, '--name', name, '--cpus', '1', '--memory', '256M', '--user', '0',
                 '--wait', '--command', 'sh', '--', '-c', FIRST, wait=60)['id']
    for part, mode in (('nginx.conf', '644'), ('tool', '755'), ('run', '755')):
        vx('machine', 'fs', 'write', machine, '/srv/' + part, '--input', os.path.join(HERE, 'machine', part), '--mode', mode)
    vx('machine', 'fs', 'write', machine, '/srv/go', '--input', '/dev/null')
    if not waited(lambda: tool(machine, 'client') == 'connection 1 served' and health(machine)[0] == 'healthy', 40):
        raise Failed(f'nginx does not serve: {tool(machine, "check")}, {tool(machine, "client")}')
    time.sleep(2)
    return machine


def trigger(machine):
    """The bug: the worker is killed while 49 clients are connected. The one that always is connects again."""
    said = tool(machine, 'bug')
    if said != 'done':
        raise Failed(f'the bug was not brought on: {said}')
    if not waited(lambda: tool(machine, 'client') == 'connection 2 served', 10):
        raise Failed(f'the client did not come back: {tool(machine, "client")}')


def pair(machine, name='ngx'):
    """The same machine captured while it is healthy, and once it is sick."""
    healthy = capture(machine, f'{name}-healthy')
    trigger(machine)
    if health(machine)[0] != 'sick':
        raise Failed(f'the bug did not come: {tool(machine, "check")}')
    time.sleep(1)
    return healthy, capture(machine, f'{name}-sick')
