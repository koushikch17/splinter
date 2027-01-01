#!/usr/bin/env python3
"""Puts brains with a planted fault on trial. Each must be found out by the page it maps, before a machine sees that page.

usage: sudo python3 module/live/test_trial.py FOLDER [--built PLACE]
FOLDER is the folder of build.sh, with its module loaded. It needs no machine: processes use the module's memory as a machine would.
Each fault is tried twice. Without the gate it must do harm, or it proves nothing. With the gate there must be none."""
import argparse
import contextlib
import ctypes
import mmap
import os
import signal
import struct
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swap  # noqa: E402
from hold import PAGE, order  # noqa: E402
from test_refuse import build  # noqa: E402

PAGES = 256
SERVED = r'(?s:(^static struct errunion_u32_\d+ fault_served__\d+\([^\n]*\) \{\n(?:(?!^\}).)*?)'     # the function in host.c that answers a fault
OWNED = r'(?s:(^static struct errunion_Chain_Owned_\d+ Chain_owned__[^\n]*\) \{\n(?:(?!^\}).)*?)'      # the one that makes a page for a write
RACE = 'without its lock'      # this one does harm only when two processors meet, which no test can order
HOLE = 'gives memory where the machine has none'
DISK = 'leaves out what was put away on the disk'
# What is planted, where, and what the module must say about it.
FAULTS = (
    ("opens a page that all copies share for writing", 'host.c', SERVED + r'(Region_markMappedBelow__\d+\(t2, a1\);\n  t\d+ = virtax_insert\(a2, t\d+, )false)',
     r'\1\2true', "not the machine's own"),
    ('does not mark what a machine writes', 'host.c', SERVED + r'Region_markWritten__\d+\(t2, a1\);)', r'\1', 'without its marks'),
    ('takes the page next door', 'host.c', SERVED + r'(Chain_below__\d+\(t\d+, )a1,)', r'\1\2(a1 ^ 1),', 'other bytes'),
    ('does not mark a page it shows from below', 'host.c', SERVED + r'Region_markMappedBelow__\d+\(t2, a1\);)', r'\1', 'without its mark'),
    ('shows zeros where there is data', 'host.c', SERVED + r'(t\d+ = virtax_insert\(a2, )t\d+, false\))', r'\1\2virtax_zero_page(), false)', 'other bytes'),
    ('answers a fault with an error', 'c/fault.c', r'^(static vm_fault_t virtax_memory_fault\(struct vm_fault \*vmf\)\n\{\n)',
     r'\1\tif ((vmf->pgoff & 63) == 13)\n\t\treturn VM_FAULT_SIGBUS;\n', 'an error for an answer'),
    ('copies the page next door for a write', 'host.c', OWNED + r'(Chain_below__\d+\(t\d+, )a1,)', r'\1\2(a1 ^ 1),', 'a new page in the machine'),
    ('forgets to copy', 'host.c', OWNED + r'virtax_page_copy\(t\d+, t\d+\);)', r'\1', 'a new page in the machine'),
    ("puts the page that all copies share into the machine's own layer", 'host.c', OWNED + r'virtax_page_copy\((t\d+), (t\d+)\);)',
     r'\1virtax_page_put(\2); virtax_page_get(\3); \2 = \3;', 'a page of a layer below, open for writing'),
    ("leaves zeros in the machine's own layer after a read", 'host.c', SERVED + r'(t\d+ = Chain_below__\d+\(t\d+, a1,))',
     r'\1{ signed int f = 0; (void)virtax_store_offer(t9->store, a1, virtax_page_new(), &f); } \2', 'a new page in the machine'),
    ('throws away the zeros that a machine has', 'host.c', SERVED + r'(t\d+ = Layer_lookup__\d+\((t\d+), a1\);))',
     r'\1(void)virtax_store_drop(\3->store, a1, virtax_zero_page()); \2', 'machine has'),
    ('says that there is no memory left', 'c/fault.c', r'^(static vm_fault_t virtax_memory_fault\(struct vm_fault \*vmf\)\n\{\n)',
     r'\1\tif ((vmf->pgoff & 63) == 13)\n\t\treturn VM_FAULT_OOM;\n', 'an error for an answer'),
    (HOLE, 'c/fault.c', r'^(static vm_fault_t virtax_memory_fault\(struct vm_fault \*vmf\)\n\{\n)',
     r'\1\tif (vmf->pgoff >= 256)\n\t\treturn virtax_insert(vmf, virtax_zero_page(), false);\n', 'where the machine has no memory'),
    (DISK, 'host.c', r'(?s:(^static struct errunion_opt_ptr_kernel_Page_\d+ Layer_storePage__\d+\([^\n]*\) \{\n(?:(?!^\}).)*?)(t\d+ = t\d+ == UINT64_C\(0\);))',
     r'\1t7 = true;', 'did not bring back'),
    ('locks another page than it maps', 'host.c', r'^(static uint32_t Region_bucketOf__\d+\(uint64_t const a0\) \{\n(?:(?!^\}).*\n)*? return )(t\d+);', r'\1\2 ^ 1;', RACE),
)
failures = []
made = 0


def check(what, good, more=''):
    print('ok  ' if good else 'FAIL', what, more, flush=True)
    if not good:
        failures.append(what)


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
        answer(self.control, 5, struct.pack('<2I', 0, 0) + self.own + self.region + bytes(16 + 64 * 72), 0)
        return layer

    def gone(self):
        os.close(self.file)
        answer(self.control, 9, self.region + bytes(8), 64)


def use(first, second):
    """What two machines started from the same point do. Says what went wrong with their memory."""
    first.map().told()
    second.map()
    harm = []
    for machine in (first, second):
        harm += [f'page {page} read wrong at the start' for page in machine.wrong()]
    for page in range(0, PAGES, 3):
        first.write(page)
    for page in range(1, PAGES, 3):
        first.write(page, other=True)      # written through one mapping, read through the other
    harm += [f'page {page} read wrong after writing' for view in (first.view, first.other) for page in first.wrong(view)]
    harm += [f"page {page} of the other machine changed" for page in second.wrong()]
    harm += [f'page {page} was written, and the next point would miss it' for page in sorted(first.written - first.told())]
    return harm


def watched(first, second):
    """Uses them in a process of its own, which a fault may kill. Gives back what went wrong."""
    reads, writes = os.pipe()
    child = os.fork()
    if not child:
        signal.alarm(30)      # a fault that is never answered is harm too
        try:
            said = use(first, second)
            os.write(writes, (f'{len(said)}: {said[0]}' if said else 'none').encode())
        except BaseException:
            os.write(writes, traceback.format_exc()[-400:].encode())
        os._exit(0)
    os.close(writes)
    with os.fdopen(reads) as said:
        harm = said.read()
    killed = os.waitpid(child, 0)[1]
    return f'the process was killed by signal {os.WTERMSIG(killed)}' if os.WIFSIGNALED(killed) else harm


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
        os.close(self.go)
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


def held(control):
    """Bytes in memory, bytes put away, room, layers and regions, as the module counts them."""
    return struct.unpack('<5Q', order(control, 12, bytes(40)))


def counts():
    return {what: int(swap.read(f'pages_{what}')) for what in ('checked', 'unsure', 'wrong')}


def hole(machine):
    """Asks for memory past the machine's end, which must kill who asks."""
    child = os.fork()
    if not child:
        signal.alarm(30)
        mmap.mmap(machine.file, 2 * PAGES * PAGE)[(PAGES + 5) * PAGE]
        os._exit(0)
    killed = os.waitpid(child, 0)[1]
    return 'none' if os.WIFSIGNALED(killed) and os.WTERMSIG(killed) == signal.SIGBUS else f'it was given memory where there is none ({killed})'


class OnDisk:
    """Puts memory away in a file as soon as it is not in use, for as long as this lasts."""
    def __init__(self, control, path):
        self.control, self.path = control, path

    def order(self, keep, path):
        answer(self.control, 11, struct.pack('<4096s3Q2I', path.encode(), keep, 0, 0, 0, 0), 4120)

    def __enter__(self):
        file = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        os.posix_fallocate(file, 0, 64 << 20)
        os.close(file)
        self.order(64 * PAGE, self.path)

    def __exit__(self, *_):
        self.order(2**64 - 1, self.path)
        for _ in range(200):      # busy until the last page put away is given up
            try:
                self.order(2**64 - 1, '')
                break
            except OSError:
                time.sleep(0.05)
        else:
            check('the file for memory can go', False)
        os.remove(self.path)


def on_trial(brain, control, disk=None):
    """Swaps to it for a trial while two machines use their memory. Gives back the harm, and how the trial went."""
    with disk or contextlib.nullcontext():
        layer, first, second = pair(control)
        until = time.monotonic() + 20
        while disk and not held(control)[1] and time.monotonic() < until:
            time.sleep(0.01)
        if disk:
            check('memory is on the disk', held(control)[1] > 0, f'{held(control)[1] // PAGE} pages')
        before = counts()
        if brain:      # without one, the trial that runs goes on
            swap.to(brain)
        harm = hole(first)
        if harm == 'none':
            harm = watched(first, second)
        first.gone()
        second.gone()
        answer(control, 10, layer + bytes(8), 64)
    return harm, {what: count - before[what] for what, count in counts().items()}


def good_brain(folder, control, away):
    brain = 'virtax_brain_a'
    swap.load(f'{folder}/a/{brain}.ko')
    harm, seen = on_trial(brain, control)
    check('a good brain passes its trial', harm == 'none' and swap.read('state') == 'trial' and seen['wrong'] == 0 and seen['checked'] > PAGES, f'{harm} {seen}')
    harm, seen = on_trial(None, control, OnDisk(control, away))
    check('also with memory on the disk', harm == 'none' and swap.read('state') == 'trial' and seen['wrong'] == 0, f'{harm} {seen}')
    hole = Machine(control, [], [bytes(PAGE)] * PAGES)      # mapped twice as large as it is
    child = os.fork()
    if not child:
        mmap.mmap(hole.file, 2 * PAGES * PAGE)[PAGES * PAGE]
        os._exit(0)
    killed = os.waitpid(child, 0)[1]
    hole.gone()
    check('it may say that there is no memory where there is none', os.WIFSIGNALED(killed) and swap.read('state') == 'trial', f'{killed} {swap.read("state")}')
    swap.confirm()
    check('and stays once it is confirmed', (swap.read('brain'), swap.read('last')) == (brain, 'done'))
    swap.to(swap.BUILT_IN)
    swap.confirm()
    said = swap.unload(brain)
    check('and can be taken out after the next swap', not said, said)


def ended(*processes):
    for process in processes:
        process.gone()
    for process in processes:      # a later one also had the files of those before it
        process.machine.gone()


def one_first(folder, file, bad, control):
    """A new brain gets one machine, and the others only after it."""
    brain = 'virtax_brain_a'
    print('== one machine first')
    layer, first, second = pair(control)
    one, two = Process(first), Process(second)
    check('two processes have a machine each', (one.heard(), two.heard()) == ('mapped', 'mapped'))

    def faults(name):
        ways = swap.calls()[name]
        return ways['fault'] + ways['mkwrite'], sum(ways.values())

    swap.load(f'{folder}/a/{brain}.ko')
    swap.write('first', one.id)
    check('the new brain gets the first machine only', swap.to(brain) == 'first' and swap.read('brain') == swap.BUILT_IN, swap.read('state'))
    os.close(first.take())
    time.sleep(0.1)
    check('it stays so when somebody else lets go of the same memory', swap.read('state') == 'first', swap.read('state'))
    harm = two.use()
    check('the second is not on it', harm == 'none' and faults(brain) == (0, 0), f'{harm} {faults(brain)}')
    harm = one.use()
    served = faults(brain)
    check('the first is, and only its faults are', harm == 'none' and served[0] == served[1] > PAGES, f'{harm} {served}')
    check('then all go there', swap.to_all() == 'trial' and swap.read('brain') == brain, swap.read('state'))
    harm = one.use(), two.use()
    check('and both are right', harm == ('none', 'none') and faults(brain)[0] > served[0], f'{harm} {faults(brain)}')
    swap.confirm()
    swap.write('first', 0)
    swap.to(swap.BUILT_IN)
    swap.confirm()
    said = swap.unload(brain)
    check('it can be taken out', not said, said)

    ended(one, two)
    answer(control, 10, layer + bytes(8), 64)
    swap.load(file)
    for gate in 'NY':
        layer, first, second = pair(control)
        one, two = Process(first), Process(second)
        one.heard(), two.heard()
        swap.write('check_trial', gate)
        swap.write('first', one.id)
        swap.to(bad)
        harm = two.use(), one.use(), two.use()
        if gate == 'N':
            check('without the gate a bad brain harms the first machine, and not the second', harm[1] != 'none' and harm[0] == harm[2] == 'none', harm)
            swap.undo()
        else:
            swap.settled()
            check('with the gate it harms none, and the old brain has the first machine back', harm == ('none',) * 3 and swap.read('last') == 'wrong', f'{harm} {swap.read("last")}')
        ended(one, two)
        answer(control, 10, layer + bytes(8), 64)
    swap.write('check_trial', 'Y')
    machine = Machine(control, [], [bytes(PAGE)] * PAGES)
    one = Process(machine)
    one.heard()
    swap.write('first', one.id)
    swap.to(bad)
    os.close(machine.file)
    machine.file = os.open('/dev/null', os.O_RDONLY)
    one.gone()
    swap.settled(wait=5)
    check('when the first machine ends, the old brain stays', (swap.read('brain'), swap.read('last')) == (swap.BUILT_IN, 'gone'), swap.read('last'))
    machine.gone()
    swap.write('first', 0)
    said = swap.unload(bad)
    check('the bad brain can be taken out', not said, said)


def bad_brain(file, brain, what, says, control, disk):
    print(f'== a brain that {what}')
    swap.load(file)
    swap.write('check_trial', 'N')
    harm, _ = on_trial(brain, control, disk)
    if says == RACE:
        print('    without the gate:', harm)
    else:
        check('without the gate it does harm', harm != 'none', harm)
    swap.undo()
    swap.write('check_trial', 'Y')
    harm, seen = on_trial(brain, control, disk)
    swap.settled()
    check('with the gate there is none', harm == 'none', harm)
    check('the old brain came back by itself', (swap.read('brain'), swap.read('last')) == (swap.BUILT_IN, 'wrong'), f'{swap.read("brain")} {swap.read("last")} {seen}')
    check('and the module says why', says in swap.read('wrong'), swap.read('wrong'))
    said = swap.unload(brain)
    check('it can be taken out', not said, said)


def main():
    options = argparse.ArgumentParser(usage=__doc__.split('usage: ')[1])
    options.add_argument('folder')
    options.add_argument('--built', help='where the bad brains are, when they are built already')
    options.add_argument('--away', default='/var/tmp/live-trial-away', help='a file to put memory away in. It must be on a real disk')
    options = options.parse_args()
    folder = os.path.abspath(options.folder)
    control = os.open('/dev/virtax-control', os.O_RDWR)
    if (swap.read('state'), swap.read('brain')) != ('idle', swap.BUILT_IN):
        sys.exit('trial: the built-in brain must be the current one')
    before = held(control)
    swap.write('trial_ms', 120000)
    try:
        good_brain(folder, control, options.away)
        with tempfile.TemporaryDirectory() as to:
            for number, (what, *how, says) in enumerate(FAULTS):
                brain = f'virtax_brain_odd{number}'
                file = f'{options.built}/{brain}.ko' if options.built else build(f'{folder}/host', to, number, *how)[0]
                bad_brain(file, brain, what, says, control, OnDisk(control, options.away) if what == DISK else None)
                if what == 'forgets to copy':
                    one_first(folder, file, brain, control)
    finally:
        swap.write('trial_ms', 0)
        swap.write('first', 0)
        if swap.read('state') in ('trial', 'first'):
            swap.undo()
    after = held(control)
    check('the module holds what it held before, so no bad brain left anything behind', after == before, f'{before} {after}')
    print(f'trial: {len(failures)} checks failed' if failures else 'trial: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
