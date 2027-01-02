"""Says what a word of a machine's memory is: whose memory it lies in and, for a static variable, its name.

It asks a copy of the sick machine, where every page is still at the address it had. Linux tells root which page
of memory is behind each address of a program (/proc/PID/pagemap), and what that address is for (/proc/PID/maps).
The word is then read through the program: when it does not hold the sick value, no name is given. Nothing is
guessed, and the proof does not use the names."""
import re
import struct
import subprocess

from splinter_mix import PAGE, WORD, Copy

MOST_PAGES = 1 << 22      # a mapping of more than 16 GiB is a reservation, and is not read
PAGEMAP = 'p=$1; shift; while [ "$1" ]; do dd if=/proc/$p/pagemap bs=4096 skip=$1 count=$2 2>/dev/null; shift 2; done'
PER_BLOCK = 512           # pages told in one such block
PROGRAMS = 'for p in /proc/[0-9]*; do echo "= ${p#/proc/} $(cat $p/comm)"; cat $p/maps; done 2>/dev/null'
SLAB = 1 << 7


def shell(machine, script, *words, wait=20):
    """What a shell script in the machine wrote, as bytes."""
    return subprocess.run(['vx', 'machine', 'exec', machine, '--', 'sh', '-c', script, 'sh', *map(str, words)],
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=wait).stdout


def content(machine, path, wait=60):
    """The bytes of a file in the machine."""
    return subprocess.run(['vx', 'machine', 'fs', 'read', machine, path], capture_output=True, timeout=wait).stdout


def programs(said):
    """{pid: (name, [(start, end, rights, offset, path)])}, from what PROGRAMS wrote."""
    found, maps = {}, None
    for line in said.splitlines():
        if line.startswith('= '):
            _, pid, name = line.split(' ', 2)
            maps = []
            found[int(pid)] = (name, maps)
        elif maps is not None and (seen := re.match(r'([0-9a-f]+)-([0-9a-f]+) (\S+) ([0-9a-f]+) \S+ \d+ *(.*)', line)):
            maps.append((int(seen[1], 16), int(seen[2], 16), seen[3], int(seen[4], 16), seen[5]))
    return found


def places(machine, pid, maps, wanted):
    """Where a program sees the pages `wanted`: {page number: its address in the program}."""
    asked = []
    for start, end, rights, _, path in maps:
        if rights[0] == 'r' and end - start <= MOST_PAGES * PAGE and path not in ('[vsyscall]', '[vvar]', '[vvar_vclock]'):
            first = start // PAGE // PER_BLOCK
            asked.append((first, (end // PAGE - 1) // PER_BLOCK - first + 1))
    asked = sorted(set(asked))
    found = {}
    told = shell(machine, PAGEMAP, pid, *[number for pair in asked for number in pair]) if asked else b''
    if len(told) != sum(count for _, count in asked) * PER_BLOCK * 8:
        return found      # the program ended, or its table is not told whole
    at = 0
    for first, count in asked:
        size = count * PER_BLOCK
        for n, entry in enumerate(struct.unpack_from(f'<{size}Q', told, at)):
            page = entry & (1 << 55) - 1
            if entry >> 63 and page in wanted:
                found.setdefault(page, (first * PER_BLOCK + n) * PAGE)
        at += size * 8
    return found


class Elf:
    """The parts of a 64-bit program file that say which variable is where."""

    def __init__(self, data):
        self.loads, self.variables = [], []
        if data[:6] != b'\x7fELF\x02\x01':
            return
        heads, sections = struct.unpack_from('<2Q', data, 32)
        head_size, heads_count, section_size, sections_count = struct.unpack_from('<4H', data, 54)
        for n in range(heads_count):
            kind, rights, offset, address, _, in_file, size = struct.unpack_from('<2I5Q', data, heads + n * head_size)
            if kind == 1:
                self.loads.append((offset, address, in_file, size, rights & 2))
        listed = [struct.unpack_from('<2I4Q2I2Q', data, sections + n * section_size) for n in range(sections_count)]
        for _, kind, _, _, offset, size, link, _, _, each in listed:
            if kind not in (2, 11):       # the two kinds of symbol tables
                continue
            names = listed[link][4]
            for name, info, _, section, value, length in struct.iter_unpack('<I2BH2Q', data[offset:offset + size // each * each]):
                if info & 15 == 1 and section and length:
                    self.variables.append((value, length, names + name))
        self.data = data

    def base(self, start, offset, writable):
        """Where address 0 of the file is, when the part of it at `offset` is seen at `start`. None when that is not clear."""
        found = {start - (address - at + offset) for at, address, in_file, _, writes in self.loads
                 if at // PAGE * PAGE <= offset < at + in_file and (writes or not writable)}
        return found.pop() if len(found) == 1 else None

    def holds(self, address):
        return any(start <= address < start + size for _, start, _, size, _ in self.loads)

    def variable(self, address):
        for start, length, name in self.variables:
            if start <= address < start + length:
                text = self.data[name:self.data.index(b'\0', name)].decode(errors='replace')
                return f'{text}+{address - start:#x}' if address > start else text
        return ''


def owner(address, maps, read):
    """What the program has at `address`. `read(path)` gives the bytes of a file."""
    here = next(n for n, (start, end, *_) in enumerate(maps) if start <= address < end)
    _, _, rights, _, path = maps[here]
    if rights[3] == 's':
        return f', shared memory {path} at {address:#x}'.replace('  ', ' ')
    if path.startswith('['):
        return f', {path.strip("[]")} at {address:#x}'
    # Variables that start as zero have no place in the file: they lie right behind the part that has one.
    first = here
    while not maps[first][4] and first and maps[first - 1][1] == maps[first][0]:
        first -= 1
    file = maps[first][4]
    if file.startswith('/') and not file.endswith(' (deleted)'):
        elf = Elf(read(file))
        base = elf.base(maps[first][0], maps[first][3], maps[first][2][1] == 'w')
        if base is not None and elf.holds(address - base):
            return f': {elf.variable(address - base) or f"data of {file} at {address - base:#x}"}'
    return f', a mapping of {path} at {address:#x}' if path else f', memory of its own at {address:#x}'


def of_linux(machine, at):
    """A word that no program sees: a variable of Linux, or one of its small objects."""
    lines = content(machine, '/proc/iomem').decode().splitlines()
    parts = {seen[3]: (int(seen[1], 16), int(seen[2], 16)) for line in lines if (seen := re.match(r' *([0-9a-f]+)-([0-9a-f]+) : (Kernel \w+)', line))}
    part = next((name for name, (start, end) in parts.items() if start <= at <= end), None)
    if part:
        symbols = [line.split()[::2] for line in content(machine, '/proc/kallsyms').decode().splitlines() if '[' not in line]
        symbols = [(int(value, 16), name) for value, name in symbols]
        text = next((value for value, name in symbols if name == '_text'), 0)
        if not text or 'Kernel code' not in parts:
            return f'Linux, {part}'
        address = text + at - parts['Kernel code'][0]
        start, name = max((one for one in symbols if text <= one[0] <= address), default=(0, ''))
        # Without its variables in the list, the nearest name may be far away and wrong.
        return f'Linux: {name}+{address - start:#x}' if address - start < 2 * PAGE else f'Linux, {part}'
    flags = shell(machine, 'dd if=/proc/kpageflags bs=8 skip=$1 count=1 2>/dev/null', at // PAGE)
    return 'Linux, one of its small objects (slab)' if len(flags) == 8 and struct.unpack('<Q', flags)[0] & SLAB else ''


def names(machine, words):
    """{address: name} for `words`, {address: the value it holds}. A word that cannot be told is left out."""
    wanted, seen, files = {at // PAGE for at in words}, {}, {}

    def read(path):
        if path not in files:
            files[path] = content(machine, path)
        return files[path]

    running = programs(shell(machine, PROGRAMS).decode(errors='replace'))
    for pid, (name, maps) in running.items():
        for page, address in places(machine, pid, maps, wanted).items():
            seen.setdefault(page, []).append((pid, name, maps, address))
    found = {}
    for at, value in words.items():
        users = seen.get(at // PAGE)
        if users:
            pid, name, maps, address = users[0]
            address += at % PAGE
            held = shell(machine, 'dd if=/proc/$1/mem bs=8 skip=$2 count=1 2>/dev/null', pid, address // WORD)
            if held == value.to_bytes(WORD, 'little'):
                more = f' and {len(users) - 1} more' if len(users) > 1 else ''
                found[at] = f'{name} (pid {pid}{more}){owner(address, maps, read)}'
        elif running and (name := of_linux(machine, at)):
            found[at] = name
    return found


def fill(certificate, sick, name='splinter-names'):
    """Puts the names into a certificate, as far as they can be told. A failure leaves them empty: a name is no proof."""
    words = {word['at']: int(word['sick'], 16) for word in certificate['words'] if word['sick']}
    if not words:
        return
    try:
        with Copy(sick, name) as copy:
            found = names(copy.id, words) if copy.running else {}
    except Exception as error:
        certificate['notes'].append(f'the words could not be named: {error!r}'[:200])
        return
    for word in certificate['words']:
        word['name'] = found.get(word['at'], '')
