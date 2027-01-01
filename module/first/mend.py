#!/usr/bin/env python3
"""Adds the repair of failed pages (mend/) to the source of virtax's kernel module. Usage: mend.py MODULE_SOURCE

virtax's own code for layers and regions is C that Zig wrote, with a number behind each name: they are looked up here."""
import os
import re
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


host = read(f'{to}/host.c')
names = {'LAYER': r'struct (Layer_\d+) \{', 'REGION': r'struct (Region_\d+) \{', 'REGIONS': r'struct (arr_256_ptr_Region_\d+) \{',
         'ALL_LAYERS': r'(Layer_all__\d+) = ', 'SHARING': r'static uint32_t (Away_sharing__\d+)\([^)]*\) \{',
         'ZAP': r'static void (Region_zap__\d+)\([^)]*\) \{', 'BUCKET': r'static uint32_t (Region_bucketOf__\d+)\([^)]*\) \{'}
lines = []
for name, pattern in names.items():
    found = set(re.findall(pattern, host))
    assert len(found) == 1, f'{name}: {found}'
    lines.append(f'#define {name} {found.pop()}\n')
write(f'{to}/zig.c', read(f'{to}/zig.c') + '\n' + ''.join(lines) + read(f'{here}/mend/bridge.c'))
write(f'{to}/c/mend.c', read(f'{here}/mend/mend.c'))
replaced(f'{to}/Kbuild', 'c/away.o', 'c/away.o c/mend.o')
replaced(f'{to}/c/main.c', 'static void __exit virtax_host_exit(void)\n{\n', 'void virtax_mend_exit(void);\n\nstatic void __exit virtax_host_exit(void)\n{\n\tvirtax_mend_exit();\n')
