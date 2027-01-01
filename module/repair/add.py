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

# A lost page is never read again. Whoever asks for it gets an error, as virtax does with a page put away that cannot be read.
page, store, runs = f'{to}/c/page.c', f'{to}/c/store.c', f'{to}/c/file.c'
replaced(page, '\treturn vmf_insert_page_mkwrite(', '\tif (PageHWPoison(page))\n\t\treturn VM_FAULT_HWPOISON;\n\treturn vmf_insert_page_mkwrite(')
replaced(page, '\treturn vm_insert_page(', '\tif (PageHWPoison(page))\n\t\treturn false;\n\treturn vm_insert_page(')
replaced(page, '\tcopy_highpage(to, from);\n', '\tif (PageHWPoison(from))\n\t\tSetPageHWPoison(to);	/* a copy of what is lost is lost too */\n\telse\n\t\tcopy_highpage(to, from);\n')
replaced(page, 'int virtax_page_to_user(u64 to, struct page *page)\n{\n\tvoid *address = kmap_local_page(page);\n\tunsigned long left = copy_to_user((void __user *)(uintptr_t)to, address, PAGE_SIZE);\n',
         'int virtax_page_to_user(u64 to, struct page *page)\n{\n\tunsigned long left;\n\tvoid *address;\n\n\tif (PageHWPoison(page))\n\t\treturn -EIO;\n\taddress = kmap_local_page(page);\n'
         '\tleft = copy_to_user((void __user *)(uintptr_t)to, address, PAGE_SIZE);\n')
replaced(page, 'bool virtax_page_is_zero(struct page *page)\n{\n\tvoid *address = kmap_local_page(page);\n\tbool zero = *(',
         'bool virtax_page_is_zero(struct page *page)\n{\n\tvoid *address;\n\tbool zero;\n\n\tif (PageHWPoison(page))\n\t\treturn false;\n\taddress = kmap_local_page(page);\n\tzero = *(')
replaced(store, '\t\t\tcopy_highpage(bounce, page);\n', '\t\t\tif (PageHWPoison(page)) {\n\t\t\t\tput_page(page);\n\t\t\t\t*failed = -EIO;\n\t\t\t\treturn NULL;\n\t\t\t}\n\t\t\tcopy_highpage(bounce, page);\n')
replaced(runs, '\tif (count == 0 || count > VIRTAX_RUN_PAGES)\n\t\treturn -EINVAL;\n\tvectors = ',
         '\tif (count == 0 || count > VIRTAX_RUN_PAGES)\n\t\treturn -EINVAL;\n\tfor (moved = 0; write && moved < count; moved++)\n\t\tif (PageHWPoison(pages[moved]))\n\t\t\treturn -EIO;\n\tvectors = ')
