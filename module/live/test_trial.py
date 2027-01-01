#!/usr/bin/env python3
"""Puts brains with a planted fault on trial. Each must be found out by the page it maps, before a machine sees that page.

usage: sudo python3 module/live/test_trial.py FOLDER [--built PLACE]
FOLDER is the folder of build.sh, with its module loaded. It needs no machine: processes use the module's memory as a machine would.
Each fault is tried twice. Without the gate it must do harm, or it proves nothing. With the gate there must be none."""
import argparse
import ctypes
import mmap
import os
import struct
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swap  # noqa: E402
from hold import PAGE, order  # noqa: E402
from test_refuse import build  # noqa: E402

PAGES = 256
SERVED = r'(?s:(^static struct errunion_u32_\d+ fault_served__\d+\([^\n]*\) \{\n(?:(?!^\}).)*?)'     # the function in host.c that answers a fault
OWNED = r'(?s:(^static struct errunion_Chain_Owned_\d+ Chain_owned__[^\n]*\) \{\n(?:(?!^\}).)*?)'      # the one that makes a page for a write
RACE = 'without its lock'      # this one does harm only when two processors meet, which no test can order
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
    ('copies the page next door for a write', 'host.c', OWNED + r'(Chain_below__\d+\(t\d+, )a1,)', r'\1\2(a1 ^ 1),', 'a new page for writing with other bytes'),
    ('forgets to copy', 'host.c', OWNED + r'virtax_page_copy\(t\d+, t\d+\);)', r'\1', 'a new page for writing with other bytes'),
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
    def __init__(self, control, layers, pages):
        global made
        made += 1
        self.control, self.pages, self.written = control, list(pages), set()
        self.own, memory = name(f'own{made}'), name(f'memory{made}')
        over = b''.join(layers).ljust(4096, b'\0')
        self.region = answer(control, 2, struct.pack('<Q2I', PAGES * PAGE, len(layers), 0) + over + self.own + bytes(64 + 80 + 64 * 72), 12)[4240:4304]
        answer(control, 4, self.region + memory + bytes(16), 136)
        self.file = os.open('/dev/virtax-memory', os.O_RDWR)
        order(self.file, 1, memory + bytes(16))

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
    return layer, Machine(control, [layer], point.pages), Machine(control, [layer], point.pages)


def held(control):
    """Bytes in memory, bytes put away, room, layers and regions, as the module counts them."""
    return struct.unpack('<5Q', order(control, 12, bytes(40)))


def counts():
    return {what: int(swap.read(f'pages_{what}')) for what in ('checked', 'unsure', 'wrong')}


def on_trial(brain, control):
    """Swaps to it for a trial while two machines use their memory. Gives back the harm, and how the trial went."""
    layer, first, second = pair(control)
    before = counts()
    swap.to(brain)
    harm = watched(first, second)
    first.gone()
    second.gone()
    answer(control, 10, layer + bytes(8), 64)
    return harm, {what: count - before[what] for what, count in counts().items()}


def good_brain(folder, control):
    brain = 'virtax_brain_a'
    swap.load(f'{folder}/a/{brain}.ko')
    harm, seen = on_trial(brain, control)
    check('a good brain passes its trial', harm == 'none' and swap.read('state') == 'trial' and seen['wrong'] == 0 and seen['checked'] > PAGES, f'{harm} {seen}')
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


def bad_brain(file, brain, what, says, control):
    print(f'== a brain that {what}')
    swap.load(file)
    swap.write('check_trial', 'N')
    harm, _ = on_trial(brain, control)
    if says == RACE:
        print('    without the gate:', harm)
    else:
        check('without the gate it does harm', harm != 'none', harm)
    swap.undo()
    swap.write('check_trial', 'Y')
    harm, seen = on_trial(brain, control)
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
    options = options.parse_args()
    folder = os.path.abspath(options.folder)
    control = os.open('/dev/virtax-control', os.O_RDWR)
    if (swap.read('state'), swap.read('brain')) != ('idle', swap.BUILT_IN):
        sys.exit('trial: the built-in brain must be the current one')
    before = held(control)
    swap.write('trial_ms', 120000)
    try:
        good_brain(folder, control)
        with tempfile.TemporaryDirectory() as to:
            for number, (what, *how, says) in enumerate(FAULTS):
                brain = f'virtax_brain_odd{number}'
                file = f'{options.built}/{brain}.ko' if options.built else build(f'{folder}/host', to, number, *how)[0]
                bad_brain(file, brain, what, says, control)
    finally:
        swap.write('trial_ms', 0)
        if swap.read('state') == 'trial':
            swap.undo()
    after = held(control)
    check('the module holds what it held before, so no bad brain left anything behind', after == before, f'{before} {after}')
    print(f'trial: {len(failures)} checks failed' if failures else 'trial: all right')
    return bool(failures)


if __name__ == '__main__':
    sys.exit(main())
