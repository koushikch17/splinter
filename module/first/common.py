"""What the two first tests share: a machine that checks its own memory all the time, and what Linux says."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'mixed'))
from splinter_mix import Failed, disk_from, vx, waited

IMAGE = 'docker.io/library/busybox:1.37'
# It writes 16 MiB anew all the time and reads it back. /m/count: how often, and how often it was wrong.
PROGRAM = '''mkdir -p /m; mount -t tmpfs none /m; dd if=/dev/urandom of=/m/a bs=1M count=16 2>/dev/null
md5sum </m/a >/m/want; n=0; bad=0
while :; do
  cat /m/a >/m/b; md5sum </m/b >/m/got
  cmp -s /m/got /m/want || bad=$((bad+1))
  n=$((n+1)); echo "$n $bad" >/m/new; mv /m/new /m/count
done'''

failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def inside(machine, command, wait=20):
    """What a command in the machine says; None when nothing comes back."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', 'sh', '-c', command], capture_output=True, text=True,
                             errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def counted(machine):
    """How often the machine checked its memory, and how often it was wrong."""
    said = (inside(machine, 'cat /m/count') or '').split()
    return (int(said[0]), int(said[1])) if len(said) == 2 else None


def whole(machine):
    """Whether the 16 MiB the machine started with are still what they were."""
    return inside(machine, 'md5sum </m/a | cmp - /m/want && echo same') == 'same'


def make(name):
    machine = vx('machine', 'create', disk_from(IMAGE, name), '--name', name, '--cpus', '1', '--memory', '256M', '--user', '0',
                 '--wait', '--', 'sh', '-c', PROGRAM, wait=60)['id']
    if not waited(lambda: (counted(machine) or (0,))[0] > 2, 30):
        raise Failed(f'the machine does not count: {inside(machine, "ls -l /m; mount | tail -3")}')
    return machine


def monitors():
    """The monitors that have a machine's memory mapped now: {process: [(from, to, offset)]}."""
    found = {}
    for process in filter(str.isdigit, os.listdir('/proc')):
        try:
            with open(f'/proc/{process}/maps') as file:
                lines = [line.split() for line in file if '/dev/virtax-memory' in line]
        except OSError:
            continue
        if lines:
            found[int(process)] = [(*(int(at, 16) for at in line[0].split('-')), int(line[2], 16)) for line in lines]
    return found


def kernel_says():
    return subprocess.run(['dmesg'], capture_output=True, text=True, errors='replace').stdout.splitlines()


def trouble(lines):
    return [line for line in lines if any(word in line for word in ('BUG', 'WARNING', 'Oops', 'Call Trace', 'general protection', 'hung task'))]
