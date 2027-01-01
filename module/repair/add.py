#!/usr/bin/env python3
"""Adds the repair of failed pages to the source of virtax's kernel module. Usage: add.py MODULE_SOURCE

virtax's own code for layers and regions is C that Zig wrote, with a number behind each name: they are looked up here."""
import os
import re
import shutil
import sys

to = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))


def read(path):
    with open(path) as file:
        return file.read()


def write(path, text):
    with open(path, 'w') as file:
        file.write(text)


def replaced(path, old, new):
    text = read(path)
    assert text.count(old) == 1, f'{path} is not the one this was written for'
    write(path, text.replace(old, new))


def only(what, pattern):
    found = set(re.findall(pattern, host))
    assert len(found) == 1, f'{what}: {found}'
    return found.pop()


host = read(f'{to}/host.c')
names = {'LAYER': r'struct (Layer_\d+) \{', 'REGION': r'struct (Region_\d+) \{', 'REGIONS': r'struct (arr_256_ptr_Region_\d+) \{',
         'ALL_LAYERS': r'(Layer_all__\d+) = ', 'SHARING': r'static uint32_t (Away_sharing__\d+)\([^)]*\) \{',
         'ZAP': r'static void (Region_zap__\d+)\([^)]*\) \{', 'BUCKET': r'static uint32_t (Region_bucketOf__\d+)\([^)]*\) \{',
         'HOLD': r'static void (Layer_hold__\d+)\([^)]*\) \{', 'PUT': r'static void (Layer_put__\d+)\([^)]*\) \{'}
lines = [f'#define {name} {only(name, pattern)}\n' for name, pattern in names.items()]
prototypes = re.sub(r'\bu(32|64)\b', r'uint\1_t', read(f'{here}/repair.h')).replace('struct xarray *', 'void *').replace('struct mutex *', 'void *')
write(f'{to}/zig.c', read(f'{to}/zig.c') + '\n' + ''.join(lines) + prototypes + read(f'{here}/bridge.c'))

# A layer that leaves virtax's list is told to the repair: Layer.zig calls Away.unlisted then, under the module's lock.
leaves = only('Away.unlisted', r'static void Away_unlisted__\d+\(struct Layer_\d+ \*const a0\) \{\n')
replaced(f'{to}/host.c', leaves, f'void virtax_repair_gone(void *layer);\n{leaves} virtax_repair_gone(a0);\n')

for name in ('repair.c', 'repair.h'):
    shutil.copy(f'{here}/{name}', f'{to}/c/{name}')
replaced(f'{to}/Kbuild', 'c/away.o', 'c/away.o c/repair.o')
replaced(f'{to}/c/main.c', 'static void __exit virtax_host_exit(void)\n{\n',
         'void virtax_repair_exit(void);\n\nstatic void __exit virtax_host_exit(void)\n{\n\tvirtax_repair_exit();\n')
replaced(f'{to}/c/main.c', 'goto storage;\n\treturn 0;\n', 'goto storage;\n\tvirtax_repair_start();\n\treturn 0;\n')
replaced(f'{to}/c/main.c', 'static int __init virtax_host_init(void)\n', 'void virtax_repair_start(void);\n\nstatic int __init virtax_host_init(void)\n')
