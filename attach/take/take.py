#!/usr/bin/env python3
"""take.py SOURCE OUT NAME TAG: virtax's whole module as a brain that lives on a stock module's variables, by pointer."""
import re, shutil, sys, os
src, out, name, tag, stock_ko = sys.argv[1:6]
import subprocess
expect = re.search(r'Build ID: ([0-9a-f]{40})', subprocess.run(['readelf', '-n', stock_ko], capture_output=True, text=True).stdout)[1]
shutil.rmtree(out, ignore_errors=True)
shutil.copytree(src, out, ignore=shutil.ignore_patterns('*.o', '*.ko', '*.mod*', '.*.cmd', 'Module.symvers', 'modules.order'))
rd = lambda p: open(f'{out}/{p}').read()
def wr(p, t): open(f'{out}/{p}', 'w').write(t)
def once(t, a, b):
    assert t.count(a) == 1, (t.count(a), a); return t.replace(a, b)
symbols = []                       # (stock's symbol, our pointer)
# Zig
host = rd('host.c')
decl = re.compile(r'^static (?!.*\bconst\b)([^(=\n]*?[ *])([A-Za-z_]\w*__\d+);\n', re.M)
vs = decl.findall(host); assert len(vs) == 36
ends = ''
for kind, v in vs:
    host, n = re.subn(rf'^static {re.escape(kind)}{v} = .*;\n', '', host, flags=re.M); assert n == 1, v
    ends += f'{kind}*vp_{v};\n'; symbols.append((v, f'vp_{v}'))
host = decl.sub(lambda m: f'extern {m[1]}*vp_{m[2]};\n#define {m[2]} (*vp_{m[2]})\n', host)
wr('host.c', host); wr('zig.c', rd('zig.c') + '\n' + ends)
# C
def cvar(path, line, kind, v, pre=''):
    t = once(rd(path), line, f'{pre}{kind} *vp_{v};\n#define {v} (*vp_{v})\n'); wr(path, t); symbols.append((v, f'vp_{v}'))
cvar('c/store.c', 'static atomic64_t virtax_held = ATOMIC64_INIT(0);\n', 'atomic64_t', 'virtax_held')
cvar('c/store.c', 'static atomic64_t virtax_writing = ATOMIC64_INIT(0);\n', 'atomic64_t', 'virtax_writing')
cvar('c/page.c', 'static struct page *virtax_zero;\n', 'struct page *', 'virtax_zero')
cvar('c/inode.c', 'static struct vfsmount *virtax_mount;\n', 'struct vfsmount *', 'virtax_mount')
cvar('c/lock.c', 'static DEFINE_MUTEX(virtax_mutex);\n', 'struct mutex', 'virtax_mutex')
cvar('c/memory.c', 'static DEFINE_MUTEX(virtax_taking);\n', 'struct mutex', 'virtax_taking')
for v in ('work', 'room'):
    cvar('c/away.c', f'static DECLARE_WAIT_QUEUE_HEAD(virtax_away_{v}_queue);\n', 'wait_queue_head_t', f'virtax_away_{v}_queue')
cvar('c/away.c', 'static atomic64_t virtax_away_generation = ATOMIC64_INIT(0);\n', 'atomic64_t', 'virtax_away_generation')
for v in ('kicked', 'flushing', 'writers', 'full'):
    cvar('c/away.c', f'static atomic_t virtax_away_{v} = ATOMIC_INIT(0);\n', 'atomic_t', f'virtax_away_{v}')
cvar('c/away.c', 'static struct task_struct *virtax_away_thread;\n', 'struct task_struct *', 'virtax_away_thread')
cvar('c/away.c', 'static DEFINE_SPINLOCK(virtax_kept_lock);\n', 'spinlock_t', 'virtax_kept_lock')
cvar('c/away.c', 'static struct {\n\tu64 slot;\n\tstruct page *page;\n} virtax_kept[VIRTAX_KEPT];\n', 'virtax_kept_t', 'virtax_kept',
     'typedef struct {\n\tu64 slot;\n\tstruct page *page;\n} virtax_kept_t[VIRTAX_KEPT];\n')
# new mappings get stock's table, so that nothing that lasts points into this module
wr('c/memory.c', once(rd('c/memory.c'), 'vma->vm_ops = &virtax_memory_vm_operations;', 'vma->vm_ops = vp_vm_ops;')
   .replace('#include "virtax.h"\n', '#include "virtax.h"\nconst struct vm_operations_struct *vp_vm_ops;\n', 1))
symbols.append(('virtax_memory_vm_operations', 'vp_vm_ops'))
os.remove(f'{out}/c/main.c'); os.remove(f'{out}/c/parallel.c')
kb0 = rd('Kbuild'); wr('Kbuild', once(kb0, ' c/parallel.o', ''))
entries = [  # file, function, return, parameters, arguments
 ('fault', 'virtax_memory_fault', 'vm_fault_t', 'struct vm_fault *a', 'a'),
 ('fault', 'virtax_memory_mkwrite', 'vm_fault_t', 'struct vm_fault *a', 'a'),
 ('fault', 'virtax_memory_map_pages', 'vm_fault_t', 'struct vm_fault *a, pgoff_t b, pgoff_t c', 'a, b, c'),
 ('memory', 'virtax_memory_open', 'int', 'struct inode *a, struct file *b', 'a, b'),
 ('memory', 'virtax_memory_release', 'int', 'struct inode *a, struct file *b', 'a, b'),
 ('memory', 'virtax_memory_unlocked_ioctl', 'long', 'struct file *a, unsigned int b, unsigned long c', 'a, b, c'),
 ('memory', 'virtax_memory_mmap', 'int', 'struct file *a, struct vm_area_struct *b', 'a, b'),
 ('control', 'virtax_control_unlocked_ioctl', 'long', 'struct file *a, unsigned int b, unsigned long c', 'a, b, c'),
 ('storage', 'virtax_storage_device_open', 'int', 'struct inode *a, struct file *b', 'a, b'),
 ('storage', 'virtax_storage_release', 'int', 'struct inode *a, struct file *b', 'a, b'),
 ('storage', 'virtax_storage_unlocked_ioctl', 'long', 'struct file *a, unsigned int b, unsigned long c', 'a, b, c'),
 ('storage', 'virtax_storage_read', 'ssize_t', 'struct file *a, char __user *b, size_t c, loff_t *d', 'a, b, c, d'),
 ('storage', 'virtax_storage_write', 'ssize_t', 'struct file *a, const char __user *b, size_t c, loff_t *d', 'a, b, c, d'),
 (None, 'virtax_away_work', 'u64', 'void', ''), (None, 'virtax_away_flush', 'void', 'void', ''), (None, 'virtax_away_listed', 'bool', 'void', ''),
]
gen = '#include "virtax.h"\n'
for f, fn, ret, par, arg in entries:
    if f: wr(f'c/{f}.c', once(rd(f'c/{f}.c'), f'static {ret} {fn}(', f'{ret} {fn}('))
    gen += f'{ret} {fn}({par});\n'
for i, (f, fn, ret, par, arg) in enumerate(entries):
    r = '' if ret == 'void' else 'return '
    gen += (f'static {ret} (*stock_{fn})({par});\nstatic {ret} new_{fn}({par})\n{{\n\tif (READ_ONCE(to_stock)) {{\n\t\tthis_cpu_inc(back[{i}]);\n'
            f'\t\t{r}stock_{fn}({arg});\n' + ('\t\treturn;\n' if ret == 'void' else '') + f'\t}}\n\tthis_cpu_inc(calls[{i}]);\n\t{r}{fn}({arg});\n}}\n')
gen += 'static void new_virtax_away_stop(void);\n'
gen += 'static struct klp_func funcs[] = {\n' + ''.join(f'\t{{ .old_name = "{fn}", .new_func = new_{fn} }},\n' for _, fn, *_ in entries) + '\t{ .old_name = "virtax_away_stop", .new_func = new_virtax_away_stop },\n\t{ }\n};\n'
gen += 'static void **const stock[] = {\n' + ''.join(f'\t(void **)&stock_{fn},\n' for _, fn, *_ in entries) + '};\n'
for s, p in symbols: gen += f'extern void *{p}_ __asm__("{p}");\n'
gen += 'static const struct { const char *name; void **to; } state[] = {\n' + ''.join(f'\t{{ "{s}", &{p}_ }},\n' for s, p in symbols) + '};\n'
c = open(os.path.dirname(os.path.abspath(__file__)) + '/take.c').read()
wr('c/take.c', c.replace('/*GENERATED*/', gen).replace('WAYS', str(len(entries))).replace('@TAG@', tag).replace('@EXPECT@', ''.join('\\x' + expect[i:i + 2] for i in range(0, 40, 2))))
kb = rd('Kbuild'); kb = once(kb, 'obj-m := virtax_host.o', f'obj-m := {name}.o'); kb = once(kb, 'virtax_host-y := c/main.o', f'{name}-y := c/take.o')
wr('Kbuild', kb)
print(len(symbols), 'variables by pointer,', len(entries), 'entries')
