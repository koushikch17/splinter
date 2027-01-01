#ifndef VIRTAX_PART_H
#define VIRTAX_PART_H

#include <linux/mm.h>
#include <linux/module.h>

/* The part of the module that answers faults. owner is NULL for the one built in. */
struct virtax_part {
	struct module *owner;
	vm_fault_t (*fault)(struct vm_fault *vmf);
	vm_fault_t (*mkwrite)(struct vm_fault *vmf);
};

int virtax_part_set(const struct virtax_part *part);

#endif
