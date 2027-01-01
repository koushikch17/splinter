"""A virtax machine with virtax 0.1.28's own fabric speaker, a switch (FRR) beside it, and virtax issue 3139 in it.

A switch that runs BFD falls silent, and the speaker's check of it fails. The switch comes back without BFD:
its session comes up and it tells its routes, but the check still counts as failed, so the speaker installs
none of them for as long as it runs. The issue was reported by LSUDOKO, and is mended after 0.1.28."""
import hashlib
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import Failed, capture, vx, waited

IMAGE = 'quay.io/frrouting/frr:10.5.0'
CACHE = os.environ.get('SPLINTER_CACHE', '/var/cache/splinter')
WORKER_SHA256 = '4d7a5917d445228269d93cf04aab88e4fce1eee4136a5eb46a8a4ee7bf85c862'
FIRST = 'until [ -e /srv/go ]; do sleep 0.2; done; exec /srv/run'


def files():
    """What get-speaker.sh fetched: virtax's released worker, which has the speaker in it, and glibc for it."""
    place = os.path.join(CACHE, 'virtax-0.1.28')
    worker = os.path.join(place, 'virtax-worker')
    if not os.path.exists(worker):
        raise Failed(f'{worker} is missing: run speaker/get-speaker.sh')
    with open(worker, 'rb') as file:
        if hashlib.file_digest(file, 'sha256').hexdigest() != WORKER_SHA256:
            raise Failed(f'{worker} is not the release it should be')
    found = {'virtax-worker': worker}
    for name in os.listdir(os.path.join(place, 'glibc')):
        found['glibc/' + name] = os.path.join(place, 'glibc', name)
    for name in ('run', 'tool', 'switch.conf', 'speaker.toml'):
        found[name] = os.path.join(HERE, 'machine', name)
    return found


def tool(machine, *words, wait=20):
    """Runs machine/tool inside the machine and gives what it said; None when nothing came back."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', '/srv/tool', *words],
                             capture_output=True, text=True, errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def health(machine, wait=20):
    """The switch tells one new route. healthy: the host installs it. sick: it does not, while the switch
    told it, the session is up and every program runs. void: anything else."""
    said = tool(machine, 'check', wait=wait)
    seen = re.fullmatch(r'route (\d) told (\d) session (\d) programs (\d)/4', said or '')
    if not seen:
        return 'void', 'no answer from the machine'
    route, told, session, programs = seen.groups()
    if programs != '4':
        return 'void', f'{programs} of 4 programs run'
    if (told, session) != ('1', '1'):
        return 'void', said
    return ('healthy' if route == '1' else 'sick'), ''


def make(name='speaker'):
    """A machine whose speaker has a session to a switch without BFD, and the switch's route installed."""
    inside = files()
    disk = vx('disk', 'from-image', IMAGE, '--name', name, wait=120)['id']
    vx('disk', 'wait', disk, wait=120)
    machine = vx('machine', 'create', disk, '--name', name, '--cpus', '1', '--memory', '512M', '--user', '0',
                 '--wait', '--command', 'sh', '--', '-c', FIRST, wait=60)['id']
    vx('machine', 'exec', machine, '--', 'mkdir', '-p', '/srv/glibc')
    for where, source in inside.items():
        plain = where.endswith(('.conf', '.toml'))
        vx('machine', 'fs', 'write', machine, '/srv/' + where, '--input', source, '--mode', '644' if plain else '755', wait=60)
    vx('machine', 'fs', 'write', machine, '/srv/go', '--input', '/dev/null')
    if not waited(lambda: tool(machine, 'state') == 'session 1 check 0 route 1 programs 4/4', 60):
        raise Failed(f'the speaker does not carry: {tool(machine, "state")}')
    return machine


def trigger(machine):
    """The bug, as the issue tells it: BFD runs, the switch falls silent, and comes back without BFD."""
    if tool(machine, 'bug', wait=110) != 'done':
        raise Failed(f'the bug was not brought on: {tool(machine, "log")}')


def pair(machine, name='speaker'):
    """The same machine captured before the bug and after it. Both times the switch runs no BFD,
    its session is up and it tells its routes."""
    if health(machine)[0] != 'healthy':
        raise Failed('not healthy at first')
    time.sleep(2)
    healthy = capture(machine, f'{name}-healthy')
    trigger(machine)
    sick = capture(machine, f'{name}-sick')
    if health(machine)[0] != 'sick':
        raise Failed('the bug did not come')
    return healthy, sick
