"""Memory as a machine has it, but of no machine: the exam that new code sits before any machine gets it.

A process reads and writes every page of it: pages with data, pages without, and pages of zeros, each of them shared with a layer below.
Then it compares every byte. update.py uses it, and test_trial.py for its planted faults."""
import contextlib
import ctypes
import mmap
import os
import select
import signal
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hold import PAGE, order  # noqa: E402

PAGES = 256
made = 0
notes = None      # a file: what is made here is written into it, so that it can be taken away when this program is killed


def note(kind, what):
    if notes:
        notes.write(f'{kind} {what.hex()}\n')
        notes.flush()


def sweep(file):
    """Takes away what a killed program left in the module, from its notes. Says how much that was."""
    found, control = 0, os.open('/dev/virtax-control', os.O_RDWR | os.O_CLOEXEC)
    try:
        for kind, what in sorted((line.split() for line in file if line.endswith('\n')), reverse=True):      # regions before the layers under them
            order_is, at = {'region': (9, 64), 'layer': (10, 64)}[kind]
            found += struct.unpack_from('<I', order(control, order_is, bytes.fromhex(what) + bytes(8)), at)[0] == 0
    finally:
        os.close(control)
    return found


def name(text):
    return f'trial-{text}-{os.getpid()}'.encode().ljust(64, b'\0')


def answer(control, number, body, failure):
    """An order that must be taken; `failure` is where its answer says why not."""
    said = order(control, number, body)
    assert struct.unpack_from('<I', said, failure)[0] == 0, f'order {number} was not taken: {struct.unpack_from("<I", said, failure)[0]}'
    return bytes(said)


class Machine:
    """A region on the layers given, in a memory of its own, and what each of its pages must hold."""
    def __init__(self, control, layers, pages, zeros=()):
        global made
        made += 1
        self.control, self.pages, self.written = control, list(pages), set()
        self.own, memory = name(f'own{made}'), name(f'memory{made}')
        over = b''.join(layers).ljust(4096, b'\0')
        self.region = answer(control, 2, struct.pack('<Q2I', PAGES * PAGE, len(layers), 0) + over + self.own + bytes(64 + 80 + 64 * 72), 12)[4240:4304]
        note('region', self.region)
        for page in zeros:      # the page of zeros, as virtax lays it for a point's empty pages
            answer(control, 15, self.region + struct.pack('<4Q2I', page * PAGE, PAGE, 0, 0, 0, 0), 96)
            self.pages[page] = bytes(PAGE)
        answer(control, 4, self.region + memory + bytes(16), 136)
        self.memory = memory
        self.file = self.take()

    def take(self):
        file = os.open('/dev/virtax-memory', os.O_RDWR)
        order(file, 1, self.memory + bytes(16))
        return file

    def map(self):
        """Twice. A child does not inherit these mappings, so each process makes its own."""
        self.view, self.other = (mmap.mmap(self.file, PAGES * PAGE) for _ in range(2))
        return self

    def write(self, page, other=False):
        """Only the first half, so that the rest must have been copied from below."""
        new = os.urandom(16) * (PAGE // 32)
        self.pages[page] = new + self.pages[page][PAGE // 2:]
        self.written.add(page)
        (self.other if other else self.view)[page * PAGE:page * PAGE + PAGE // 2] = new

    def wrong(self, view=None):
        view = view or self.view
        return [page for page, want in enumerate(self.pages) if view[page * PAGE:(page + 1) * PAGE] != want]

    def told(self):
        """The pages written since last asked, as the module tells them to whoever takes a point."""
        found = mmap.mmap(-1, 16 * PAGES)
        at = ctypes.addressof(ctypes.c_char.from_buffer(found))
        said = answer(self.control, 6, self.region + struct.pack('<5Q2I', at, PAGES, 0, 0, 0, 0, 0), 104)
        runs = [struct.unpack_from('<2Q', found, 16 * number) for number in range(struct.unpack_from('<Q', said, 80)[0])]
        return {start // PAGE + page for start, size in runs for page in range(size // PAGE)}

    def freeze(self):
        """Its pages become a layer that others can lie on. Gives back the layer's name."""
        layer, self.own = self.own, name(f'own{made}-after')
        note('layer', layer)
        answer(self.control, 5, struct.pack('<2I', 0, 0) + self.own + self.region + bytes(16 + 64 * 72), 0)
        return layer

    def gone(self):
        os.close(self.file)
        answer(self.control, 9, self.region + bytes(8), 64)


class Process:
    """A process that uses a machine's memory when it is told to, as a monitor would."""
    def __init__(self, machine):
        self.machine = machine
        (wait, self.go), (self.said, tell) = os.pipe(), os.pipe()
        self.id = os.fork()
        if self.id:
            os.close(wait)
            os.close(tell)
            return
        # Nothing of the program that it comes from may go on here, whatever happens.
        try:
            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, signal.SIG_DFL)
            # It may hang in new code for ever. Whoever waits for the end of what the program says must not wait for it.
            nothing = os.open('/dev/null', os.O_RDWR)
            for file in map(int, os.listdir('/proc/self/fd')):
                if file < 3:
                    os.dup2(nothing, file)
                elif file not in (wait, tell, machine.file, nothing):
                    with contextlib.suppress(OSError):
                        os.close(file)
            self.work(machine, wait, tell)
        finally:
            os._exit(1)

    def work(self, machine, wait, tell):
        machine.map()
        os.write(tell, b'mapped')
        while os.read(wait, 1):
            harm = [page for page in machine.wrong()]
            for page in range(PAGES):
                machine.write(page, other=page % 2)
            harm += [page for view in (machine.view, machine.other) for page in machine.wrong(view)]
            with mmap.mmap(machine.file, PAGES * PAGE) as fresh:      # each page is asked for anew
                harm += machine.wrong(fresh)
            os.write(tell, f'{len(harm)} wrong'.encode() if harm else b'none')
        os._exit(0)

    def started(self):
        os.write(self.go, b'x')

    def heard(self):
        return os.read(self.said, 100).decode() or 'it was killed'

    def use(self):
        os.write(self.go, b'x')
        return self.heard()

    def gone(self):
        os.close(self.go)
        os.close(self.said)
        os.kill(self.id, signal.SIGKILL)      # a later process holds the other end of its pipe too
        os.waitpid(self.id, 0)


def pair(control):
    """Two machines on one layer with data in two of three pages. Gives back the layer too."""
    point = Machine(control, [], [bytes(PAGE)] * PAGES).map()
    for page in range(PAGES):
        if page % 3 != 2:
            point.pages[page] = point.view[page * PAGE:(page + 1) * PAGE] = os.urandom(16) * (PAGE // 16)
    layer = point.freeze()
    for view in (point.view, point.other):
        view.close()
    point.gone()
    return layer, *(Machine(control, [layer], point.pages, zeros=range(0, PAGES, 7)) for _ in range(2))


def hole(machine):
    """Asks for memory past the machine's end, which must kill who asks."""
    child = os.fork()
    if not child:
        signal.alarm(30)
        mmap.mmap(machine.file, 2 * PAGES * PAGE)[(PAGES + 5) * PAGE]
        os._exit(0)
    killed = os.waitpid(child, 0)[1]
    return 'none' if os.WIFSIGNALED(killed) and os.WTERMSIG(killed) == signal.SIGBUS else f'it was given memory where there is none ({killed})'


class Exam:
    """One process with such memory. It asks for no page before `start`, so that the new code can be given it first."""
    def __init__(self):
        self.control = os.open('/dev/virtax-control', os.O_RDWR | os.O_CLOEXEC)
        self.layer, self.machine, spare = pair(self.control)
        spare.gone()
        self.student = Process(self.machine)
        assert self.student.heard() == 'mapped'
        self.id, self.start = self.student.id, self.student.started

    def result(self, wait):
        """`none` when all bytes were right, what was wrong, or None when there is no answer yet."""
        if not select.select([self.student.said], [], [], wait)[0]:
            return None
        said = self.student.heard()
        return hole(self.machine) if said == 'none' else said

    def over(self):
        """Gives all of it back. False when the process hangs in the new code: then it cannot."""
        for end in (self.student.go, self.student.said):
            os.close(end)
        with contextlib.suppress(ProcessLookupError):
            os.kill(self.student.id, signal.SIGKILL)
        until = time.monotonic() + 5
        while not os.waitpid(self.student.id, os.WNOHANG)[0]:
            if time.monotonic() > until:
                return False
            time.sleep(0.01)
        self.machine.gone()
        answer(self.control, 10, self.layer + bytes(8), 64)
        os.close(self.control)
        if notes:
            notes.truncate(0)
        return True
