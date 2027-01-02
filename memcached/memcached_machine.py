"""A virtax machine with memcached 1.6.45 from its own image, and faults in it that a seed draws.

A fault is one number in one of memcached's own variables, overwritten while it runs. Planted, not a bug.
Nobody chooses it: the seed shuffles the variables of memcached's symbol table that it can write, and draws a place
in each and a value. The first draw that keeps the machine sick for 30 seconds, with memcached still running, is the fault."""
import os
import random
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'mixed'))
from names import PROGRAMS, Elf, content, programs, shell
from splinter_mix import Copy, Failed, disk_from, vx, waited

IMAGE = 'docker.io/library/memcached:1.6.45'
PROGRAM = '/usr/local/bin/memcached'
FIRST = 'until [ -e /srv/go ]; do sleep 0.2; done; exec /srv/run'
STAYS = 30      # seconds that a fault must last
LOOKS = (1, 5, 10, 15, 20, 25, STAYS)


def tool(machine, *words, wait=20):
    """Runs machine/tool inside the machine and gives what it said; None when nothing came back."""
    try:
        ran = subprocess.run(['vx', 'machine', 'exec', machine, '--', '/srv/tool', *map(str, words)],
                             capture_output=True, text=True, errors='replace', stdin=subprocess.DEVNULL, timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return ran.stdout.strip()


def health(machine, wait=20):
    """healthy: memcached does everything that `tool check` asks. sick: it runs, and does not. void: anything else."""
    said = tool(machine, 'check', wait=wait)
    seen = re.fullmatch(r'good (\d) programs (\d+)/1 \((.*)\)', said or '')
    if not seen:
        return 'void', 'no answer from the machine'
    if seen[2] != '1':
        return 'void', f'{seen[2]} of 1 programs run'
    return ('healthy', '') if seen[1] == '1' else ('sick', seen[3])


def make(name, cpus=1):
    """A machine that serves, with one client connected, ready to be captured."""
    disk = disk_from(IMAGE, name)
    machine = vx('machine', 'create', disk, '--name', name, '--cpus', str(cpus), '--memory', '256M', '--user', '0',
                 '--wait', '--command', 'sh', '--', '-c', FIRST, wait=60)['id']
    for part in ('run', 'tool'):
        vx('machine', 'fs', 'write', machine, '/srv/' + part, '--input', os.path.join(HERE, 'machine', part), '--mode', '755')
    vx('machine', 'fs', 'write', machine, '/srv/go', '--input', '/dev/null')
    if not waited(lambda: health(machine)[0] == 'healthy', 40):
        print(tool(machine, 'look'))
        print(subprocess.run(['vx', 'machine', 'logs', machine], capture_output=True, text=True, errors='replace').stdout[-3000:], flush=True)
        raise Failed(f'memcached does not serve: {tool(machine, "check")}')
    time.sleep(2)
    return machine


# ---- the faults ----

def writable(maps):
    """The parts of memory where the program's own variables are and can be written."""
    found, end_before = [], None
    for start, end, rights, _, path in maps:
        # Variables that start as zero have no place in the file: they lie right behind the part that has one.
        if 'w' in rights and (path == PROGRAM or not path and start == end_before):
            found.append((start, end))
            end_before = end
    return found


def variables_of(elf, maps):
    """[(name, address in the running program, size)] of all its variables that it can write, by address."""
    start, _, _, offset, _ = next(part for part in maps if part[4] == PROGRAM)
    base, parts, found = elf.base(start, offset, False), writable(maps), {}
    if base is None:
        raise Failed('it is not clear where memcached lies in memory')
    for value, size, name in sorted(elf.variables):
        at = base + value
        if any(begin <= at and at + size <= end for begin, end in parts):
            found.setdefault(at, (elf.data[name:elf.data.index(b'\0', name)].decode(), at, size))
    return [found[at] for at in sorted(found)]


def variables(machine):
    maps = [maps for name, maps in programs(shell(machine, PROGRAMS).decode(errors='replace')).values() if name == 'memcached']
    if len(maps) != 1:
        raise Failed(f'{len(maps)} programs are called memcached')
    found = variables_of(Elf(content(machine, PROGRAM)), maps[0])
    if not found:
        raise Failed('memcached names no variables')
    return found


def draws(listed, seed, part, parts):
    """Draws without end for server `part` of `parts`: (variable, offset, size, change). No two servers share a variable."""
    listed = list(listed)
    random.Random(f'{seed} variables').shuffle(listed)
    mine, draw = listed[part - 1::parts], random.Random(f'{seed} server {part}')
    while True:
        for name, at, size in mine:
            offset = draw.randrange((size + 3) // 4) * 4
            change = draw.choice(('zero', 'one', 'all ones', 'one bit', 'any'))
            yield (name, at, size), offset, min(4, size - offset), (change, draw.getrandbits(32))


def changed(old, change):
    """The bytes `old` after a change."""
    kind, number = change
    bits = 8 * len(old)
    now = int.from_bytes(old, 'little')
    new = {'zero': 0, 'one': 1, 'all ones': -1, 'one bit': now ^ 1 << number % bits, 'any': number}[kind]
    return (new % (1 << bits)).to_bytes(len(old), 'little')


def plant(machine, fault):
    """Writes the fault into the running memcached."""
    tool(machine, 'poke', fault['at'], fault['new'])


def lasts(point, fault, name):
    """What a copy of the healthy point is with this fault: `sick` only when it is that at each look for 30 seconds."""
    try:
        with Copy(point, name) as copy:
            if not copy.running:
                return 'void'
            plant(copy.id, fault)
            began = time.monotonic()
            for look in LOOKS:
                time.sleep(max(0, began + look - time.monotonic()))
                outcome = health(copy.id, 8)[0]
                if outcome != 'sick':
                    return outcome
            return 'sick'
    except Failed:
        return 'void'
