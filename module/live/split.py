#!/usr/bin/env python3
"""Splits a copy of virtax's module source into the part that stays and a part that can be replaced.

usage: split.py SOURCE OUT shell          the shell, virtax_host, with the first brain built in
       split.py SOURCE OUT brain NAME     a brain that can be loaded, NAME.ko

With ATTACH=1 the shell is virtax_attach, which takes over a virtax_host that runs, and the brain is one for that shell.
Both get the repair of failed pages, which module/repair/add.py puts into the copy first.
It stops when the source is not as it expects: each text it changes must be there exactly once."""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# What Linux may keep and what both brains must share stays in the shell. So every lasting variable of these files moves there.
BRAIN = ('store', 'page', 'file', 'inode', 'fault', 'control', 'memory', 'storage', 'away')
SHELL = ('main', 'parallel', 'heap', 'lock')
CALLS = ('virtax_repair_listed(a0);', 'virtax_repair_gone(a0);', 'virtax_repair_gathered();')


def once(text, old, new, where):
    assert text.count(old) == 1, f'{where}: {text.count(old)} times: {old!r}'
    return text.replace(old, new)


def cut(text, start, where):
    """Takes out the definition that begins with `start`."""
    assert text.count(start) == 1, f'{where}: {start!r}'
    at = text.index(start)
    return text[:at] + text[text.index('\n};\n', at) + 4:]


# The layout tables.

def plain(name):
    """Zig's name of a struct without its number, which changes from build to build."""
    return re.sub(r'_\d+\b', '', name)


def fields(body):
    found = []
    for line in re.sub(r'/\*.*?\*/', '', body, flags=re.S).split('\n'):
        if line := line.strip():
            field = re.fullmatch(r'(.*?)([A-Za-z_]\w*)(\[\d+\])?( zig_nonstring)?;', line)
            assert field, f'a field that cannot be read: {line!r}'
            found.append((field[2], field[1].strip() + (field[3] or '')))
    return found


def layout(table, records, constants=()):
    """C for a table of every field of the records. The compiler itself checks that no field is missing in it."""
    rows, checks = [], []
    for c_name, label, body in records:
        end = '0'
        for field, kind in fields(body):
            what = f'{label}.{field} {plain(kind)}'
            assert len(what) < 88, what
            size = f'sizeof((({c_name} *)0)->{field})'
            rows.append(f'\t{{ "{what}", offsetof({c_name}, {field}), {size} }},')
            checks.append(f'_Static_assert(offsetof({c_name}, {field}) == VIRTAX_UP({end}, _Alignof(__typeof__((({c_name} *)0)->{field}))), '
                          f'"a field before {label}.{field} is missing");')
            end = f'(offsetof({c_name}, {field}) + {size})'
        rows.append(f'\t{{ "{label}", 0, sizeof({c_name}) }},')
        checks.append(f'_Static_assert(sizeof({c_name}) == VIRTAX_UP({end}, _Alignof({c_name})), "the last field of {label} is missing");')
    rows += [f'\t{{ "{label}", 0, {value} }},' for label, value in constants]
    return '\n'.join(['', '#ifndef offsetof', '#define offsetof(t, f) __builtin_offsetof(t, f)', '#endif',
                      '#define VIRTAX_UP(n, a) (((n) + (a) - 1) / (a) * (a))', *checks,
                      f'static const struct virtax_layout {table}_rows[] = {{', *rows, '};',
                      f'extern const struct virtax_layout_table {table};',
                      f'const struct virtax_layout_table {table} = {{ sizeof({table}_rows) / sizeof({table}_rows[0]), {table}_rows }};', ''])


# The Zig, as the C that Zig wrote.

ATTACH = bool(os.environ.get('ATTACH'))      # the state is stock's own, reached by pointers


def move_variables(host):
    """Its variables become the fields of one object, which the shell owns. Gives back the text and each one's first value."""
    declared = re.compile(r'^static (?!.*\bconst\b)([^(=\n]*?[ *])([A-Za-z_]\w*)__(\d+);\n', re.M)
    variables = sorted((found[2], found[3], found[1]) for found in declared.finditer(host))
    assert len({name for name, _, _ in variables}) == len(variables) == 36, len(variables)
    first = {}
    for name, number, kind in variables:
        defined = re.compile(rf'^static {re.escape(kind)}{name}__{number} = (.*);\n', re.M)
        values = defined.findall(host)
        assert len(values) == 1, (name, values)
        first[name] = values[0]
        host = defined.sub('', host)
    assert not re.search(r'^static (?!.*\bconst\b)[^(\n]*__\d+ = ', host, re.M), 'a variable was left behind'
    block = ['struct virtax_state {', *(f' {kind}{name};' for name, _, kind in variables), '};', 'extern struct virtax_state virtax_state;',
             *(f'#define {name}__{number} virtax_state.{name}' for name, number, _ in variables), '']
    if ATTACH:
        block = [line for line in block if not line.startswith(('extern struct virtax_state', '#define '))]
        block += ['struct virtax_state_at {', *(f' {kind}*{name};' for name, _, kind in variables), '};', 'extern struct virtax_state_at virtax_state_at;',
                  *(f'#define {name}__{number} (*virtax_state_at.{name})' for name, number, _ in variables), '']
    global STATE
    STATE = [(name, number) for name, number, _ in variables]
    at = declared.search(host).start()
    return declared.sub('', host[:at] + '\n'.join(block) + host[at:]), first


def state_records(host):
    """Every struct that can be reached from the state, and the numbers that give a slot its meaning."""
    bodies = {found[1]: found[2] for found in re.finditer(r'^struct (\w+) \{\n(.*?)\n\};$', host, re.M | re.S)}
    bodies |= {found[1]: found[2].replace('; ', ';\n') for found in re.finditer(r'^struct (\w+) \{ (.*?) \};$', host, re.M)}
    reached, left = {}, ['virtax_state']
    while left:
        if (name := left.pop()) not in reached:
            reached[name] = bodies[name]
            assert 'union' not in bodies[name], f'{name} holds a union, which the table cannot tell'
            left += re.findall(r'struct (\w+)', bodies[name])
    constants = []
    for name in ('Away_slot_mask', 'Away_writing_mask', 'Away_most_slots'):
        values = re.findall(rf'^static uint64_t const {name}__\d+ = UINT64_C\((\d+)\);', host, re.M)
        assert len(values) == 1, name
        constants.append((name, f'{values[0]}u'))
    return sorted(((f'struct {name}', plain(name), body) for name, body in reached.items()), key=lambda record: record[1]), constants


def let_go(host):
    """A brain that is to leave does not wait for room, and its putting away of pages ends its turn."""
    for function in ('room', 'handInRoom'):
        found = re.findall(rf'^static signed int Away_{function}__\d+\(uint64_t const a0\) \{{\n.*?^\}}\n', host, re.M | re.S)
        assert len(found) == 1, function
        host = once(host, found[0], once(found[0], 'virtax_away_wait(', 'virtax_brain_wait(', function), function)
    host = once(host, 'zig_extern signed int virtax_away_wait(uint64_t a0);\n', 'zig_extern signed int virtax_away_wait(uint64_t a0);\n'
                'zig_extern signed int virtax_brain_wait(uint64_t a0);\nzig_extern bool virtax_brain_leaving(void);\n', 'host.c')
    found = re.findall(r'^uint64_t Away_virtax_away_work__\d+\(void\) \{\n.*?^\}\n', host, re.M | re.S)
    assert len(found) == 1, 'virtax_away_work'
    # The head of the loop that puts away a page at a time, with no lock held. 1 is how long the thread rests, in ms.
    work, heads = re.subn(r'^( t4 = UINT8_C\(0\);\n zig_loop_\d+:\n)', r'\1 if (virtax_brain_leaving()) return UINT64_C(1);\n', found[0], flags=re.M)
    assert heads == 1, 'the loop of virtax_away_work'
    return once(host, found[0], work, 'host.c')


# The files.

def known(makefile):
    """Only parts that are known here are built. One that somebody added would be left out without a word, so it stops instead."""
    parts = re.search(r'^virtax_host-y := ((?:.*\\\n)*.*)$', makefile, re.M)[1].replace('\\\n', ' ').split()
    wanted = [f'c/{file}.o' for file in (*SHELL, *BRAIN)] + ['zig.o']
    assert sorted(parts) == sorted(wanted), f'Kbuild: nobody has looked at {sorted(set(parts) ^ set(wanted))}'


def split(source, out, kind, name):
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(source, out, ignore=shutil.ignore_patterns('*.o', '*.ko', '*.mod*', '.*.cmd', 'Module.symvers', 'modules.order'))

    def read(path):
        with open(f'{out}/{path}') as file:
            return file.read()

    def write(path, text):
        with open(f'{out}/{path}', 'w') as file:
            file.write(text)

    def change(path, *changes, more=''):
        text = read(path)
        for old, new in changes:
            text = once(text, old, new, path)
        write(path, text + more)

    def body(path, struct):
        found = re.findall(rf'^struct {struct} \{{\n(.*?)\n\}};', read(path), re.M | re.S)
        assert len(found) == 1, struct
        return [(f'struct {struct}', struct, found[0])]

    known(read('Kbuild'))
    subprocess.run([sys.executable, f'{HERE}/../repair/add.py', out, kind], check=True)
    host, first = move_variables(read('host.c'))
    host = let_go(host)
    records, constants = state_records(host)
    # fits() in the shell compares these numbers too, so a brain that does not call the repair is refused
    constants += [('calls of ' + call.split('(')[0], f'{host.count(chr(10) + " " + call) + host.count("; " + call)}u') for call in CALLS]
    constants += [('looks at failed pages', f"{sum(read(f'c/{file}.c').count('PageHWPoison(') for file in BRAIN)}u")]
    write('host.c', host)
    more = layout('virtax_layout_zig', records, constants)
    if kind == 'shell' and ATTACH:
        more += '\nstruct virtax_state_at virtax_state_at;\nEXPORT_SYMBOL_GPL(virtax_state_at);\n'
    if kind == 'shell' and not ATTACH:
        more += '\nstruct virtax_state virtax_state = {\n' + ''.join(f'\t.{name_} = {value},\n' for name_, value in first.items())
        more += '};\nEXPORT_SYMBOL_GPL(virtax_state);\n\n'
    if kind == 'shell':
        for name_ in ('Memory', 'Region', 'Chain', 'Layer'):
            found = re.findall(rf'^struct ({name_}_\d+) \{{$', host, re.M)
            assert len(found) == 1, name_
            more += f'#define {name_.upper()} {found[0]}\n'
        found = re.findall(r'^static uint32_t (Region_bucketOf__\d+)\(uint64_t const a0\) \{$', host, re.M)
        assert len(found) == 1, 'Region.bucketOf'
        more += f'#define BUCKET {found[0]}\n'
        with open(f'{HERE}/gate.c') as file:
            more += file.read()
    change('zig.c', ('#include "c/hooks.h"\n', '#include <linux/export.h>\n#include "c/hooks.h"\n#include "c/layout.h"\n'), more=more)

    text = read('c/virtax.h')
    at = text.rindex('#endif')
    write('c/virtax.h', text[:at] + '#include "shell.h"\n\n' + text[at:])
    change('c/store.c', ('static atomic64_t virtax_held = ATOMIC64_INIT(0);\n', ''), ('static atomic64_t virtax_writing = ATOMIC64_INIT(0);\n', ''),
           ('\txa_init(&store->pages);\n', ''), ('\tspin_lock_init(&store->emptying);\n', '\tvirtax_store_locks(&store->pages, &store->emptying);\n'),
           more=layout('virtax_layout_store', body('c/store.c', 'virtax_store'),
                       [(name_, name_) for name_ in ('VIRTAX_SLOT_BITS', 'VIRTAX_KEPT', 'sizeof(struct virtax_kept_slot)', 'sizeof(struct virtax_brain)')]))
    text = once(read('c/page.c'), 'static struct page *virtax_zero;\n', '', 'c/page.c')
    for function in (r'^#if VIRTAX_CAN_INSERT\nvm_fault_t virtax_insert\(.*?^#endif\n\n', r'^bool virtax_insert_near\(.*?^\}\n\n'):      # only the shell maps pages
        text, times = re.subn(function, '', text, flags=re.M | re.S)
        assert times == 1, f'c/page.c: {function} is there {times} times'
    write('c/page.c', text)
    change('c/inode.c', ('static struct vfsmount *virtax_mount;\n', ''))
    change('c/fault.c', ('const struct vm_operations_struct virtax_memory_vm_operations = {', 'const struct vm_operations_struct virtax_brain_faults = {'),
           ('\trelease_fault_lock(vmf);\n', '\tvirtax_gate_released();\n\trelease_fault_lock(vmf);\n'))
    change('c/memory.c', ('static DEFINE_MUTEX(virtax_taking);\n', ''), more=layout('virtax_layout_taken', body('c/memory.c', 'virtax_taken')))
    change('c/storage.c', ('init_rwsem(&handle->finishing);', 'virtax_handle_lock(&handle->finishing);'), more=layout('virtax_layout_handle', body('c/storage.c', 'virtax_handle')))
    for device in ('control', 'memory', 'storage'):
        path = f'c/{device}.c'
        write(path, cut(read(path), f'struct miscdevice virtax_{device}_device = {{', path))
        change(path, (f'static const struct file_operations virtax_{device}_operations = {{\n\t.owner = THIS_MODULE,\n',
                      f'const struct file_operations virtax_brain_{device} = {{\n'))

    text = read('c/away.c')
    at = text.index('static int virtax_away_loop(void *unused)')
    thread = text[at:]
    write('c/away.c', text[:at])
    change('c/away.c', *((line, '') for line in (
        'static DECLARE_WAIT_QUEUE_HEAD(virtax_away_work_queue);\n', 'static DECLARE_WAIT_QUEUE_HEAD(virtax_away_room_queue);\n',
        'static atomic64_t virtax_away_generation = ATOMIC64_INIT(0);\n', 'static atomic_t virtax_away_kicked = ATOMIC_INIT(0);\n',
        'static atomic_t virtax_away_flushing = ATOMIC_INIT(0);\n', 'static struct task_struct *virtax_away_thread;\n',
        '#define VIRTAX_KEPT 4096\nstatic DEFINE_SPINLOCK(virtax_kept_lock);\nstatic struct {\n\tu64 slot;\n\tstruct page *page;\n} virtax_kept[VIRTAX_KEPT];\n',
        'static atomic_t virtax_away_writers = ATOMIC_INIT(0);\n', 'static atomic_t virtax_away_full = ATOMIC_INIT(0);\n')))
    for call in ('work', 'flush', 'listed'):
        thread = once(thread, f'virtax_away_{call}()', f'brain_away_{call}()', 'the thread')

    left = []
    for file in BRAIN:      # the tests' own switches may stay in each brain: no release has them
        text = re.sub(r'#ifdef VIRTAX_TEST_HOOKS\n.*?\n#(else|endif)', '', read(f'c/{file}.c'), flags=re.S)
        left += re.findall(r'^static (?!const|inline|noinline)[^(\n]*(?:;|= .*)$|^static DE(?:FINE|CLARE)_.*$', text, re.M)
    # Its type of file system is only used by the shell's own copy, at load and unload.
    assert left == ['static struct file_system_type virtax_fs = {'], f'lasting variables nobody has looked at: {left}'

    for file in ('shell.h', 'layout.h', 'brain.c'):
        shutil.copy(f'{HERE}/{file}', f'{out}/c/{file}')
    parts = ' '.join(f'c/{file}.o' for file in (*BRAIN, 'brain')) + ' zig.o'
    flags = read('Kbuild')
    flags = flags[flags.index('ccflags-$'):]
    shell = (*SHELL, 'repair')
    if kind == 'shell':
        change('c/lock.c', ('\tmutex_lock(&table[bucket]);\n', '\tmutex_lock(&table[bucket]);\n\tvirtax_gate_locked(table, bucket);\n'),
               ('\tmutex_unlock(&table[bucket]);\n', '\tvirtax_gate_unlocking(table, bucket);\n\tmutex_unlock(&table[bucket]);\n'))
        with open(f'{HERE}/shell.c') as file:
            write('c/shell.c', file.read() + ('' if ATTACH else thread))
        if ATTACH:
            os.remove(f'{out}/c/main.c')
            os.remove(f'{out}/c/parallel.c')        # stock's own is used
            made_for = os.environ.get('MADE_FOR', '')        # the build ID that the virtax_host that runs must have: build.sh gives it
            assert re.fullmatch('[0-9a-f]{40}', made_for), f'MADE_FOR is no build ID: {made_for!r}'
            write('c/made_for.h', '#define VIRTAX_MADE_FOR ' + ', '.join(f'0x{made_for[at:at + 2]}' for at in range(0, 40, 2)) + '\n')
            change('c/lock.c', ('static DEFINE_MUTEX(virtax_mutex);\n', 'struct mutex *virtax_at_mutex;\n#define virtax_mutex (*virtax_at_mutex)\n'))
            for file in ('attach.h', 'ways.h'):
                shutil.copy(f'{HERE}/../attach/{file}', f'{out}/c/{file}')
            with open(f'{HERE}/../attach/attach.c') as file:
                write('c/attach.c', file.read().replace('/*STATE*/', ''.join(f'\t{{ "{n}__{k}", &virtax_state_places[{i}] }},\n' for i, (n, k) in enumerate(STATE))))
            name = 'virtax_attach'
            shell = tuple('attach' if file == 'main' else file for file in shell if file != 'parallel')
        else:
            change('c/main.c', ('\tvirtax_host_forget();\n', '\tvirtax_switch_exit();\n\tvirtax_host_forget();\n'))
        write('Kbuild', f'obj-m := {name}.o\n{name}-y := ' + ' '.join(f'c/{file}.o' for file in (*shell, 'shell')) + f' {parts}\n{flags}')
    else:
        for file in SHELL:
            os.remove(f'{out}/c/{file}.c')
        write('Kbuild', f'obj-m := {name}.o\n{name}-y := {parts}\nccflags-y += -DVIRTAX_LOADABLE\n{flags}')
        change('Makefile', ("M='$(CURDIR)'", "M='$(CURDIR)' KBUILD_EXTRA_SYMBOLS='$(SYMBOLS)'"))

    for file in BRAIN:      # attached, a failed page is treated as stock does until the repair is on
        write(f'c/{file}.c', re.sub(r'\bPageHWPoison\(', 'virtax_page_failed(', read(f'c/{file}.c')))
    if ATTACH:
        change('c/memory.c', ('vma->vm_ops = &virtax_memory_vm_operations;', 'vma->vm_ops = virtax_at_faults;'))
        write('Kbuild', read('Kbuild') + 'ccflags-y += -DVIRTAX_ATTACH\n')


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5) or sys.argv[3] not in ('shell', 'brain') or (sys.argv[3] == 'brain') != (len(sys.argv) == 5):
        sys.exit(__doc__.split('\n\n')[1])
    split(*sys.argv[1:4], sys.argv[4] if len(sys.argv) == 5 else 'virtax_host')
