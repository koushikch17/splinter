"""Mixed machines on virtax: a copy of a point with some of its memory from elsewhere.

Needs virtax with the changes in virtax/patches. Runs as root on the worker, because
the monitor reads what to put in from /run/virtax/mix. A machine that takes too long
to answer is not waited for: a wrong mix can leave a machine that never answers."""
import json
import os
import struct
import subprocess
import time

DIRECTORY = '/run/virtax/mix'
MAGIC = b'splmix01'
PAGE = 4096
WORD = 8


class Failed(Exception):
    """virtax did not do what it was asked."""


def vx(*arguments, wait=30):
    """Runs vx and gives its answer as JSON."""
    try:
        ran = subprocess.run(['vx', '--json', *arguments], capture_output=True, text=True, timeout=wait)
    except subprocess.TimeoutExpired:
        raise Failed(f'vx {arguments[0]} {arguments[1]}: no answer within {wait} s') from None
    if ran.returncode:
        raise Failed(f'vx {arguments[0]} {arguments[1]}: {(ran.stderr + ran.stdout).strip()[-300:]}')
    return json.loads(ran.stdout) if ran.stdout.strip() else {}


def disk_from(image, name, times=3, pause=5):
    """A disk made from an image, ready to use. A download can break off, so it is tried a few times."""
    for left in reversed(range(times)):
        disk = vx('disk', 'from-image', image, '--name', name, wait=120)['id']
        try:
            vx('disk', 'wait', disk, wait=120)
            return disk
        except Failed as failed:
            try:
                vx('disk', 'remove', disk)
            except Failed:
                pass      # virtax may have put it away itself
            if not left:
                raise
            print(f'{failed}\nthe image is fetched again', flush=True)
            time.sleep(pause)


def mix_file(parts, keep=False):
    """The file the monitor follows: `parts` is [(address, bytes)]; `keep` asks for the whole memory too."""
    parts = sorted(parts)
    places = b''.join(struct.pack('<2Q', at, len(data)) for at, data in parts)
    return MAGIC + struct.pack('<3Q', int(keep), len(parts), 0) + places + b''.join(data for _, data in parts)


def capture(machine, name):
    """A point of the machine. It is finished when this returns: only then may the machine be changed."""
    point = vx('machine', 'capture', machine, '--name', name)['id']
    vx('point', 'wait', point, wait=60)
    return point


def start_id(machine, wait=5):
    """What tells one start of a machine's Linux from another; None when the machine does not say. virtax starts a
    machine again when its Linux crashed, and that looks healthy but is no cure.
    It is where Linux put the first program's vdso, which is random at each start and the same in every copy.
    (boot_id would not do: Linux makes it up only when it is first read, so each copy may get its own.)"""
    try:
        ran = subprocess.run(['vx', 'machine', 'fs', 'read', machine, '/proc/1/maps'],
                             capture_output=True, text=True, errors='replace', timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    return next((line.split('-')[0] for line in ran.stdout.splitlines() if line.endswith('[vdso]')), None)


def end(machine):
    vx('machine', 'stop', machine, '--force', '--wait')
    vx('machine', 'remove', machine, '--disks', 'all')


def cards_of(shown):
    """The names of the network cards, from what vx says of a point or a machine."""
    return [device['name'] for device in shown['shape']['devices'] if device['kind'] == 'net']


class Copy:
    """A machine that carries on from `point`, with `parts` put in before it runs.

    When the point has network cards, the copy has them too, in quarantine unless `net` names a network.
    `running` is False when the machine did not come up; `why` then says what virtax said."""

    def __init__(self, point, name, parts=(), keep=False, net=None, wait=15, raw=None):
        os.makedirs(DIRECTORY, mode=0o700, exist_ok=True)
        shown = vx('point', 'get', point)
        boot = next(disk['disk'] for disk in shown['disks'] if disk['name'] == 'boot')
        self.id, self.why, self.network = None, '', None
        self.disk = vx('disk', 'copy', boot, '--name', name)['id']
        try:
            vx('disk', 'wait', self.disk)
            wanted = mix_file(parts, keep) if raw is None else raw
            with open(self._file('mix'), 'wb') as file:
                file.write(wanted)
            nets = self._nets(cards_of(shown), name, net)
            self.id = vx('machine', 'create', self.disk, '--point', point, '--name', name, *nets)['id']
            vx('machine', 'wait', self.id, 'running', wait=wait)
        except Failed as failed:
            self.why = str(failed)
        # The monitor says how much it put in. Without that, this is a plain copy and not a mix.
        self.done = None
        if os.path.exists(self._file('done')):
            with open(self._file('done')) as file:
                self.done = tuple(int(number) for number in file.read().split())
        self.running = not self.why and self.done == (len(parts), sum(len(data) for _, data in parts))

    def _nets(self, cards, name, net):
        """What gives the copy the cards of its machine: virtax refuses a copy that has others.

        It would go on talking as if it were the machine. So its cards get an empty network that is made for
        this copy alone. Egress `none` is not enough: virtax still lets a machine reach the neighbours on its network."""
        if net:
            return [word for card in cards or ['eth0'] for word in ('--net', f'{card}={net}')]
        if not cards:
            return []
        self.network = vx('network', 'create', '--name', name)['id']
        return [word for card in cards for word in ('--net', f'{card}={self.network}', '--egress', f'{card}=none')]

    def _file(self, kind):
        return f'{DIRECTORY}/{self.disk}.{kind}'

    def memory(self):
        """The memory as the point has it, for a copy made with `keep`."""
        with open(self._file('mem'), 'rb') as file:
            return file.read()

    def lines(self, wait=3):
        """What the machine's program has written; nothing when the machine does not answer."""
        try:
            ran = subprocess.run(['vx', 'machine', 'logs', self.id], capture_output=True, text=True, errors='replace', timeout=wait)
        except subprocess.TimeoutExpired:
            return []
        return ran.stdout.splitlines()

    def end(self):
        try:
            if self.id:
                end(self.id)
            else:
                vx('disk', 'remove', self.disk)
            if self.network:       # only now: virtax keeps a network that a machine is on
                vx('network', 'remove', self.network)
        finally:
            for kind in ('mix', 'done', 'mem'):
                if os.path.exists(self._file(kind)):
                    os.remove(self._file(kind))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.end()


def memory_of(point, name, net=None):
    """The whole memory of a point."""
    with Copy(point, name, keep=True, net=net) as copy:
        if copy.done is None:
            raise Failed(f'the memory of {point} was not kept: {copy.why}')
        return copy.memory()


def differing(one, other):
    """The addresses of the words that differ, by the address of their page."""
    pages = {}
    for page in range(0, len(one), PAGE):
        if one[page:page + PAGE] != other[page:page + PAGE]:
            pages[page] = [at for at in range(page, page + PAGE, WORD) if one[at:at + WORD] != other[at:at + WORD]]
    return pages


def waited(ask, wait):
    """The first true answer of `ask` within `wait` seconds, or its last one."""
    until = time.monotonic() + wait
    while not (answer := ask()) and time.monotonic() < until:
        time.sleep(0.2)
    return answer
