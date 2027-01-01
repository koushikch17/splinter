"""A machine with Redis, and twelve ways to break it. Most are one order or one setting, as an operator could give
by mistake. They are planted, not bugs. What the search is given is the same for all of them."""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from splinter_mix import Failed, capture, vx, waited

IMAGE = 'docker.io/library/redis:7.4.2'
FIRST = 'until [ -e /srv/go ]; do sleep 0.2; done; exec /srv/run'
ORDER = '/srv/tool order '
FAULTS = {
    'too-few-clients': ORDER + 'CONFIG SET maxclients 1',
    'no-memory-left': ORDER + 'CONFIG SET maxmemory 1',
    'waits-for-replicas': ORDER + 'CONFIG SET min-replicas-to-write 1',
    'clients-paused': ORDER + 'CLIENT PAUSE 100000000 ALL',
    'became-a-replica': ORDER + 'REPLICAOF 127.0.0.1 1',
    'password-asked': ORDER + 'CONFIG SET requirepass secret',
    'user-switched-off': ORDER + 'ACL SETUSER default off',
    'set-not-allowed': ORDER + 'ACL SETUSER default -set',
    # Redis refuses to store after a save failed, until one succeeds. What made it fail is gone again by then.
    'save-failed-once': ORDER + 'CONFIG SET save \'"3600 1"\'; mkdir /srv/data/dump.rdb; ' + ORDER + 'SET a b; '
                        + ORDER + 'BGSAVE; sleep 1; rmdir /srv/data/dump.rdb',
    'no-open-files-left': 'prlimit --nofile=8:1024 --pid "$(/srv/tool redis)"',
    'no-ports-left': 'echo 6379 6379 > /proc/sys/net/ipv4/ip_local_port_range',
    'redis-stopped': 'kill -STOP "$(/srv/tool redis)"',
}


def inside(machine, command, wait=20):
    """Runs a shell command in the machine; None when nothing came back."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'bash', '-c', command],
                             capture_output=True, text=True, errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip()


def health(machine, wait=20):
    """healthy: a new client stores a value and reads it back. sick: it does not, and Redis is there. void: anything else."""
    said = inside(machine, '/srv/tool check', wait)
    seen = re.match(r'good (\d) programs (\d)/1', said or '')
    if not seen:
        return 'void', 'no answer from the machine'
    if seen[2] != '1':
        return 'void', '0 of 1 programs run'
    return ('healthy', '') if seen[1] == '1' else ('sick', '')


def make(name='fault'):
    disk = vx('disk', 'from-image', IMAGE, '--name', name, wait=120)['id']
    vx('disk', 'wait', disk, wait=120)
    machine = vx('machine', 'create', disk, '--name', name, '--cpus', '1', '--memory', '256M', '--user', '0',
                 '--wait', '--command', 'sh', '--', '-c', FIRST, wait=60)['id']
    for part in ('run', 'tool'):
        vx('machine', 'fs', 'write', machine, '/srv/' + part, '--input', os.path.join(HERE, 'machine', part), '--mode', '755')
    vx('machine', 'fs', 'write', machine, '/srv/go', '--input', '/dev/null')
    if not waited(lambda: health(machine)[0] == 'healthy', 40):
        raise Failed('Redis does not serve')
    time.sleep(2)
    return machine


def pair(machine, fault, name='fault'):
    """The machine captured before the fault and after it."""
    healthy = capture(machine, name + '-healthy')
    said = inside(machine, FAULTS[fault])
    time.sleep(1)
    outcome, why = health(machine)
    if outcome != 'sick':
        vx('point', 'remove', healthy)
        raise Failed(f'{fault}: the machine is {outcome} {why}, not sick. It said {said}')
    return healthy, capture(machine, name + '-sick')
