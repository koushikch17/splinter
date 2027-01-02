#!/usr/bin/env python3
"""Holds one call inside a brain and swaps the brains meanwhile. Usage, as root: hold.py

It needs the module with both brains loaded, and no virtax. The held call is an order to read a page of a region into
memory that userfaultfd watches: the module waits in the middle of its copy until that memory is given its page."""
import ctypes
import errno
import fcntl
import mmap
import os
import select
import struct
import subprocess
import sys
import threading
import time

A, B = os.environ.get('BRAINS', 'virtax_brain_a virtax_brain_b').split()      # when attached also: stock built-in
ATTACHED = '/sys/module/virtax_attach/parameters/'
SAYS = os.environ.get('VIRTAX_HOST', ATTACHED if os.path.isdir(ATTACHED) else '/sys/module/virtax_host/parameters').rstrip('/') + '/'
PAGE, PAGES = 4096, 256
LONG = 60000
failures = []


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


def order(control, number, body):
    """One of the module's orders on a device; gives back its answer."""
    answer = bytearray(body)
    fcntl.ioctl(control, 3 << 30 | len(answer) << 16 | ord('x') << 8 | number, answer)
    return answer


# The process that is held.

def inside(region, page):
    control = os.open('/dev/virtax-control', os.O_RDWR)
    watch = ctypes.CDLL(None, use_errno=True).syscall(323, os.O_CLOEXEC)     # userfaultfd
    assert watch >= 0, os.strerror(ctypes.get_errno())
    fcntl.ioctl(watch, 0xc018aa3f, bytearray(struct.pack('<3Q', 0xaa, 0, 0)))
    to, empty = (mmap.mmap(-1, PAGE, mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS) for _ in range(2))
    at, source = (ctypes.addressof(ctypes.c_char.from_buffer(memory)) for memory in (to, empty))
    fcntl.ioctl(watch, 0xc020aa00, bytearray(struct.pack('<4Q', at, PAGE, 1, 0)))     # watch for its missing page
    zeros = ctypes.create_string_buffer(PAGE)
    body = region + struct.pack('<6Q2I', page * PAGE, PAGE, at, ctypes.addressof(zeros), PAGE // 16, 0, 0, 0)
    read = threading.Thread(target=order, args=(control, 14, body), daemon=True)
    read.start()
    if not select.select([watch], [], [], 10)[0]:
        sys.exit('the order did not touch the watched memory')
    print('inside', flush=True)
    sys.stdin.readline()
    fcntl.ioctl(watch, 0xc028aa03, bytearray(struct.pack('<5Q', at, source, PAGE, 0, 0)))     # give it a page
    read.join(10)
    print('stuck' if read.is_alive() else to[:].hex(), flush=True)
    os._exit(0)


class Held:
    """A read that is now inside the current brain."""
    def __init__(self, memory, page):
        self.want = memory.pages[page]
        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), 'inside', memory.region.hex(), str(page)],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        check('a read is held inside the current brain', self.process.stdout.readline().strip() == 'inside')

    def let_go(self):
        try:
            said = self.process.communicate('\n', timeout=20)[0].strip()
        except subprocess.TimeoutExpired:
            said = 'stuck'
        check('let go, it read the right bytes', said == self.want.hex(), '' if len(said) > 20 else said)


# What the shell says and is told.

def says(what):
    with open(SAYS + what) as file:
        return file.read().strip()


def tell(what, text):
    """Writes it; gives back the name of the error, or None."""
    file = os.open(SAYS + what, os.O_WRONLY)
    try:
        os.write(file, str(text).encode())
    except OSError as error:
        return errno.errorcode[error.errno]
    finally:
        os.close(file)


def calls(brain, way):
    lines = {name: dict(entry.split('=') for entry in ways) for name, *ways in map(str.split, says('calls').splitlines())}
    return int(lines[brain][way])


def waited(what, wanted, seconds):
    until = time.monotonic() + seconds
    while says(what) != wanted:
        if time.monotonic() > until:
            return False
        time.sleep(0.01)
    return True


def swap(to, state):
    """Orders a swap and waits for the state it should come to."""
    said = tell('brain', to)
    check(f'a swap to {to} is taken and comes to {state}', said is None and waited('state', state, 5), said or says('state'))


def ended(how, current):
    """The swap is over: how it ended and which brain is current."""
    idle = waited('state', 'idle', 10)
    found = says('state'), says('last'), says('brain')
    check(f'the swap ends: {how}, current {current}', idle and found[1:] == (how, current), ' '.join(found))


class Memory:
    """A region of the module, in a memory, with known bytes."""
    def __init__(self, control):
        def name(text):
            return f'{text}-{os.getpid()}'.encode().ljust(64, b'\0')
        self.control = control
        made = order(control, 2, struct.pack('<Q2I4096s64s64s', PAGES * PAGE, 0, 0, b'', name('hold-own'), b'') + bytes(80 + 64 * 72))
        assert struct.unpack('<I', made[12:16])[0] == 0, 'the module made no region'
        self.region = bytes(made[4240:4304])
        put = order(control, 4, self.region + name('hold-memory') + bytes(16))
        assert struct.unpack('<I', put[136:140])[0] == 0, 'the region went into no memory'
        self.file = os.open('/dev/virtax-memory', os.O_RDWR)
        order(self.file, 1, name('hold-memory') + bytes(16))
        self.pages = [os.urandom(16) * (PAGE // 16) for _ in range(PAGES)]
        self.next = 0
        with mmap.mmap(self.file, PAGES * PAGE) as view:
            view[:] = b''.join(self.pages)

    def right(self, brain):
        """Maps it anew, writes one page and reads all: new faults, which `brain` should answer."""
        other = B if brain == A else A
        before = calls(brain, 'fault'), calls(other, 'fault')
        self.pages[self.next] = os.urandom(16) * (PAGE // 16)
        with mmap.mmap(self.file, PAGES * PAGE) as view:
            view[self.next * PAGE:(self.next + 1) * PAGE] = self.pages[self.next]
            wrong = sum(view[at * PAGE:(at + 1) * PAGE] != page for at, page in enumerate(self.pages))
        self.next = (self.next + 1) % (PAGES // 2)     # the other half is for the held reads
        new = calls(brain, 'fault') - before[0], calls(other, 'fault') - before[1]
        check(f'memory is right, and {brain} answered the new faults', not wrong and new[0] > 0 and new[1] == 0,
              f'{wrong} pages wrong; {new[0]} faults here, {new[1]} in the other')

    def gone(self):
        os.close(self.file)
        order(self.control, 9, self.region + bytes(8))


def orders_without_sense():
    for what, text, wanted in (('brain', A, 'EALREADY'), ('brain', 'virtax_brain_none', 'ENOENT'), ('confirm', 1, 'EINVAL'), ('undo', 1, 'EINVAL')):
        said = tell(what, text)
        check(f'{text} written to {what} gives {wanted}', said == wanted, said or 'no error')
    check('and nothing changed', (says('state'), says('brain')) == ('idle', A))


def held_then_let_go(memory):
    before = calls(A, 'control_14')
    held = Held(memory, 200)
    check(f'the read is counted in {A}', calls(A, 'control_14') == before + 1)
    swap(B, 'draining')
    time.sleep(1)
    memory.right(B)
    said = tell('brain', A)
    check('an order during a swap gives EBUSY', said == 'EBUSY', said or 'no error')
    check('the swap still waits for the read', (says('state'), says('brain')) == ('draining', B), says('state'))
    held.let_go()
    ended('done', B)
    check('drain_us says how long it waited', int(says('drain_us')) > 900000, says('drain_us'))
    memory.right(B)


def held_past_the_limit(memory):
    tell('limit_ms', 1000)
    held = Held(memory, 201)
    began = time.monotonic()
    swap(A, 'draining')
    back = waited('brain', B, 5)
    check('past the limit the old brain comes back', back and time.monotonic() - began > 0.9, f'{time.monotonic() - began:.1f} s')
    memory.right(B)
    held.let_go()
    ended('limit', B)
    memory.right(B)
    tell('limit_ms', 10000)


def trials(memory):
    tell('trial_ms', 1000)
    swap(A, 'trial')
    memory.right(A)
    ended('expired', B)
    memory.right(B)

    swap(A, 'trial')
    said = tell('confirm', 1)
    check('confirm is taken', said is None, said or '')
    time.sleep(1.5)
    ended('done', A)
    memory.right(A)

    tell('trial_ms', LONG)
    swap(B, 'trial')
    memory.right(B)
    said = tell('brain', A)
    check('an order during a trial gives EBUSY', said == 'EBUSY', said or 'no error')
    said = tell('undo', 1)
    check('undo is taken', said is None, said or '')
    ended('undone', A)
    memory.right(A)

    swap(B, 'trial')
    held = Held(memory, 202)
    tell('undo', 1)
    check('undo with a read inside the new brain: the old one is back', waited('brain', A, 2), says('brain'))
    time.sleep(0.5)
    check('and waits for that read', says('state') == 'undoing', says('state'))
    memory.right(A)
    held.let_go()
    ended('undone', A)
    memory.right(A)


def main():
    if sys.argv[1:2] == ['inside']:
        inside(bytes.fromhex(sys.argv[2]), int(sys.argv[3]))
    before = says('limit_ms'), says('trial_ms')
    if says('state') != 'idle':
        sys.exit('hold: a swap is under way')
    tell('limit_ms', 10000)
    tell('trial_ms', 0)
    control = os.open('/dev/virtax-control', os.O_RDWR)
    memory = Memory(control)
    try:
        if says('brain') != A:
            swap(A, 'idle')
        memory.right(A)
        orders_without_sense()
        held_then_let_go(memory)
        held_past_the_limit(memory)
        trials(memory)
    finally:
        tell('limit_ms', before[0])
        tell('trial_ms', before[1])
        memory.gone()
    print(f'swaps {says("swaps")}, undos {says("undos")}, refused {says("refused")}')
    print(f'hold: {len(failures)} checks failed' if failures else 'hold: all right')
    sys.exit(bool(failures))


if __name__ == '__main__':
    main()
