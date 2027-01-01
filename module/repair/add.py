#!/usr/bin/env python3
"""Adds the repair of failed pages to the source of virtax's kernel module. Usage: add.py MODULE_SOURCE

virtax's own code for layers and regions is C that Zig wrote, with a number behind each name: they are looked up here."""
import os
import re
import shutil
import sys

to = sys.argv[1]
part = sys.argv[2] if len(sys.argv) > 2 else 'alone'      # alone: virtax's whole module, as before. shell, brain: before split.py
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
prototypes = re.sub(r'\bu(32|64)\b', r'uint\1_t', read(f'{here}/repair.h')).replace('struct xarray *', 'void *').replace('struct mutex *', 'void *').replace('struct page *', 'void *')
if part != 'brain':
    write(f'{to}/zig.c', read(f'{to}/zig.c') + '\n' + ''.join(lines) + prototypes + read(f'{here}/bridge.c'))

# A layer that leaves virtax's list is told to the repair: Layer.zig calls Away.unlisted then, under the module's lock.
leaves = only('Away.unlisted', r'static void Away_unlisted__\d+\(struct Layer_\d+ \*const a0\) \{\n')
replaced(f'{to}/host.c', leaves, f'void virtax_repair_gone(void *layer);\n{leaves} virtax_repair_gone(a0);\n')


# One that comes into the list is told too, before a machine uses it; and a merge says when it has gathered its pages.
comes = only('Layer.enlist', r'static void Layer_enlist__\d+\(struct Layer_\d+ \*const a0\) \{\n')
replaced(f'{to}/host.c', comes, f'void virtax_repair_listed(void *layer);\n{comes} virtax_repair_listed(a0);\n')
gathers = only('gatherApart', r'\n return merge_gatherApart__\d+\(a0, a1\);\n')
result = only('what gatherApart gives', r'static (struct errunion_bool_\d+) merge_gatherApart__\d+\([^)]*\) \{')
replaced(f'{to}/host.c', gathers, f'\n {{ {result} gathered ={gathers.strip()[6:]} void virtax_repair_gathered(void); virtax_repair_gathered(); return gathered; }}\n')

if part != 'brain':
    for name in ('repair.c', 'repair.h'):
        shutil.copy(f'{here}/{name}', f'{to}/c/{name}')
    if part == 'alone':
        replaced(f'{to}/Kbuild', 'c/away.o', 'c/away.o c/repair.o')
    replaced(f'{to}/c/main.c', 'static void __exit virtax_host_exit(void)\n{\n',
         'void virtax_repair_exit(void);\nvoid virtax_repair_forget(void);\n\nstatic void __exit virtax_host_exit(void)\n{\n\tvirtax_repair_exit();\n\tvirtax_repair_forget();\n')
    replaced(f'{to}/c/main.c', 'goto storage;\n\treturn 0;\n', 'goto storage;\n\tvirtax_repair_start();\n\treturn 0;\n')
    replaced(f'{to}/c/main.c', 'static int __init virtax_host_init(void)\n', 'int virtax_repair_start(void);\n\nstatic int __init virtax_host_init(void)\n')

    # A page that is being put away is in no layer: away.c has it in a table until the disk has it.
    last = "/* Copies the slot's kept page into `into`; false when none is kept. */\n"
    replaced(f'{to}/c/away.c', last, """/* For the repair, under the module's lock, which everything that changes the table of kept pages holds. */
bool virtax_repair_kept(struct page *page);
bool virtax_repair_kept(struct page *page)
{
	bool kept = false;
	u32 at;

	spin_lock(&virtax_kept_lock);
	for (at = 0; at < VIRTAX_KEPT && !kept; at++)
		kept = virtax_kept[at].page == page;
	spin_unlock(&virtax_kept_lock);
	return kept;
}

""" + last)

# A lost page is never read again. Whoever asks for it gets an error, as virtax does with a page put away that cannot be read.
# Who reads with no lock looks at the mark after the copy too, as the page may have failed meanwhile, and tries again for a while.
page, store, runs, away, control = (f'{to}/c/{name}.c' for name in ('page', 'store', 'file', 'away', 'control'))
if part == 'alone':        # else only the shell maps pages, and looks itself
    replaced(page, '\treturn vmf_insert_page_mkwrite(', '\tif (PageHWPoison(page))\n\t\treturn VM_FAULT_HWPOISON;\n\treturn vmf_insert_page_mkwrite(')
    replaced(page, '\treturn vm_insert_page(', '\tif (PageHWPoison(page))\n\t\treturn false;\n\treturn vm_insert_page(')
# A page may be broken and nobody knows it yet: copy_mc_highpage gives an error then, where an ordinary copy would stop the server.
replaced(page, '\tcopy_highpage(to, from);\n', """\tif (PageHWPoison(from) || copy_mc_highpage(to, from)) {
\t\tset_page_private(to, 1);	/* it holds nothing: VIRTAX_UNREAD in shell.h */
\t\tSetPageHWPoison(to);		/* a copy of what is lost is lost too */
\t}
""")
replaced(page, """	void *address = kmap_local_page(page);
	unsigned long left = copy_to_user((void __user *)(uintptr_t)to, address, PAGE_SIZE);

	kunmap_local(address);
""", """	unsigned long left;
	void *address;

	if (PageHWPoison(page))
		return -EIO;
	address = kmap_local_page(page);
	left = copy_to_user((void __user *)(uintptr_t)to, address, PAGE_SIZE);
	kunmap_local(address);
	if (PageHWPoison(page))
		return -EIO;
""")
replaced(page, """	void *address = kmap_local_page(page);
	bool zero = *(""", """	void *address;
	bool zero;

	if (PageHWPoison(page))
		return false;
	address = kmap_local_page(page);
	zero = *(""")
replaced(store, """	*failed = 0;
	for (;;) {
		u64 put_away;""", """	int again = 0;

	*failed = 0;
	for (;;) {
		u64 put_away;""")
replaced(store, """			copy_highpage(bounce, page);
			put_page(page);
			return bounce;
""", """			bool lost = PageHWPoison(page);

			if (!lost)
				lost = copy_mc_highpage(bounce, page) || PageHWPoison(page);
			put_page(page);
			if (!lost)
				return bounce;
			if (again++ == 50) {
				*failed = -EIO;
				return NULL;
			}
			msleep(2);
			continue;
""")
replaced(store, '#include <linux/atomic.h>\n', '#include <linux/atomic.h>\n#include <linux/delay.h>\n')
replaced(away, """	copy_highpage(into, page);
	put_page(page);
	return true;
""", """	if (copy_mc_highpage(into, page) || PageHWPoison(page)) {	/* the file has it */
		put_page(page);
		return false;
	}
	put_page(page);
	return true;
""")
replaced(runs, """	if (count == 0 || count > VIRTAX_RUN_PAGES)
		return -EINVAL;
	vectors = """, """	if (count == 0 || count > VIRTAX_RUN_PAGES)
		return -EINVAL;
	for (moved = 0; write && moved < count; moved++)
		if (PageHWPoison(pages[moved]))
			return -EIO;
	vectors = """)
replaced(control, """	long result;

	if (_IOC_TYPE(""", """	int again = 0;
	long result;

	if (_IOC_TYPE(""")
replaced(control, """	if (copy_from_user(buffer, (void __user *)argument, size)) {
		result = -EFAULT;
		goto out;
	}
	result = virtax_control_ioctl(command, buffer);
""", """read:
	if (copy_from_user(buffer, (void __user *)argument, size)) {
		result = -EFAULT;
		goto out;
	}
	result = virtax_control_ioctl(command, buffer);
	if (result == -EIO && _IOC_NR(command) == 14 && again++ < 10) {	/* read: a page that failed is rebuilt by then */
		msleep(5);
		goto read;
	}
""")
