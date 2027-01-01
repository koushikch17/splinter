#!/usr/bin/env python3
"""Makes the fault path of virtax's kernel module replaceable while machines run. Usage: shell.py MODULE_SOURCE

The functions that answer a fault are reached through a pointer. A swap sets the pointer and waits until no
fault runs in the old code, which can then be unloaded. No fault waits for a swap."""
import sys

path = sys.argv[1] + '/c/fault.c'
with open(path) as file:
    text = file.read()
old = '''	.fault = virtax_memory_fault,
	.map_pages = virtax_memory_map_pages,
	.page_mkwrite = virtax_memory_mkwrite,
'''
start = 'const struct vm_operations_struct virtax_memory_vm_operations = {\n'
assert text.count(old) == 1 and text.count(start) == 1, 'fault.c is not the one this was written for'
text = text.replace(old, old.replace('virtax_memory_fault', 'virtax_part_fault').replace('virtax_memory_mkwrite', 'virtax_part_mkwrite'))
text = text.replace(start, '''#include <linux/ktime.h>
#include <linux/srcu.h>

#include "part.h"

static const struct virtax_part virtax_built_in = { .fault = virtax_memory_fault, .mkwrite = virtax_memory_mkwrite };
static const struct virtax_part __rcu *virtax_part_now = RCU_INITIALIZER(&virtax_built_in);
DEFINE_STATIC_SRCU(virtax_part_users);
static DEFINE_MUTEX(virtax_part_swap);

static ulong swaps;
module_param(swaps, ulong, 0444);
MODULE_PARM_DESC(swaps, "how often the part was swapped");
static ulong swap_ns;
module_param(swap_ns, ulong, 0444);
MODULE_PARM_DESC(swap_ns, "how long the last swap waited for faults in the old part");

static vm_fault_t virtax_part_fault(struct vm_fault *vmf)
{
	int users = srcu_read_lock(&virtax_part_users);
	vm_fault_t answer = srcu_dereference(virtax_part_now, &virtax_part_users)->fault(vmf);

	srcu_read_unlock(&virtax_part_users, users);
	return answer;
}

static vm_fault_t virtax_part_mkwrite(struct vm_fault *vmf)
{
	int users = srcu_read_lock(&virtax_part_users);
	vm_fault_t answer = srcu_dereference(virtax_part_now, &virtax_part_users)->mkwrite(vmf);

	srcu_read_unlock(&virtax_part_users, users);
	return answer;
}

/* From here on every new fault runs in `part`. Returns once none runs in the one before, which is then let go. */
int virtax_part_set(const struct virtax_part *part)
{
	const struct virtax_part *before;
	u64 began;

	if (!try_module_get(part->owner))
		return -ENODEV;
	mutex_lock(&virtax_part_swap);
	before = rcu_replace_pointer(virtax_part_now, part, lockdep_is_held(&virtax_part_swap));
	began = ktime_get_ns();
	synchronize_srcu(&virtax_part_users);
	swap_ns = ktime_get_ns() - began;
	swaps++;
	mutex_unlock(&virtax_part_swap);
	module_put(before->owner);
	return 0;
}
EXPORT_SYMBOL_GPL(virtax_part_set);
EXPORT_SYMBOL_GPL(virtax_fault);
EXPORT_SYMBOL_GPL(virtax_taken_memory);

''' + start)
with open(path, 'w') as file:
    file.write(text)
