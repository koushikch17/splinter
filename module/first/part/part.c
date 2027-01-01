/* The answer to a fault, as c/fault.c has it, in a module of its own. It counts the faults it answers. */
#include "part.h"

int virtax_fault(void *memory, u64 offset, struct vm_fault *vmf, bool write, struct page *current_page);
void *virtax_taken_memory(struct file *file);

static atomic_long_t served = ATOMIC_LONG_INIT(0);

static int served_get(char *buffer, const struct kernel_param *parameter)
{
	return sysfs_emit(buffer, "%ld\n", atomic_long_read(&served));
}

static const struct kernel_param_ops served_operations = { .get = served_get };
module_param_cb(served, &served_operations, NULL, 0444);
MODULE_PARM_DESC(served, "how many faults this part answered");

static vm_fault_t part_answer(int answer, bool may_retry)
{
	vm_fault_t fault = answer >= 0 ? answer : answer == -ENOMEM ? VM_FAULT_OOM : VM_FAULT_SIGBUS;
	vm_fault_t done = VM_FAULT_NOPAGE | VM_FAULT_ERROR | (may_retry ? VM_FAULT_RETRY : 0);

	atomic_long_inc(&served);
	if (WARN_ON_ONCE(!(fault & done)))
		return VM_FAULT_SIGBUS;
	return fault;
}

static vm_fault_t part_fault(struct vm_fault *vmf)
{
	return part_answer(virtax_fault(virtax_taken_memory(vmf->vma->vm_file), vmf->pgoff, vmf,
					vmf->flags & FAULT_FLAG_WRITE, NULL), true);
}

static vm_fault_t part_mkwrite(struct vm_fault *vmf)
{
	return part_answer(virtax_fault(virtax_taken_memory(vmf->vma->vm_file), vmf->pgoff, vmf, true, vmf->page), false);
}

static const struct virtax_part part = { .owner = THIS_MODULE, .fault = part_fault, .mkwrite = part_mkwrite };

static int __init part_init(void)
{
	return virtax_part_set(&part);
}

/* Only reached when another part has taken over: until then the module is in use. */
static void __exit part_exit(void)
{
}

module_init(part_init);
module_exit(part_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("the part of virtax's module that answers faults");
