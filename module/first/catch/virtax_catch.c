/* Hears of a failed page of memory before Linux deals with it, through a hook on memory_failure(). */
#include <linux/ftrace.h>
#include <linux/mm.h>
#include <linux/module.h>

static ulong mine;
module_param(mine, ulong, 0600);
MODULE_PARM_DESC(mine, "the page frame this module answers for");
static ulong caught;
module_param(caught, ulong, 0400);
MODULE_PARM_DESC(caught, "how many failures it answered");

/* In our virtax_host: rebuilds the page if it can. -ENOENT: it is not in the layer that has a spare. */
int virtax_mend(unsigned long pfn);

static int catch_failure(unsigned long pfn, int flags)
{
	int answer;

	if (pfn && pfn == READ_ONCE(mine)) {
		caught++;
		pr_info("virtax_catch: page frame %#lx failed (flags %#x), and is ours\n", pfn, flags);
		return 0;
	}
	answer = virtax_mend(pfn);
	if (answer != -ENOENT)
		return answer;
	answer = memory_failure(pfn, flags);
	barrier();	/* a call and no jump, so that the hook sees that it comes from here */
	return answer;
}

static void notrace catch_hook(unsigned long ip, unsigned long parent, struct ftrace_ops *ops, struct ftrace_regs *registers)
{
	if (!within_module(parent, THIS_MODULE))
		ftrace_regs_set_instruction_pointer(registers, (unsigned long)catch_failure);
}

static struct ftrace_ops catch_ops = {
	.func = catch_hook,
#ifdef CONFIG_DYNAMIC_FTRACE_WITH_ARGS
	.flags = FTRACE_OPS_FL_IPMODIFY,
#else
	.flags = FTRACE_OPS_FL_IPMODIFY | FTRACE_OPS_FL_SAVE_REGS,
#endif
};

static int __init catch_init(void)
{
	int error = ftrace_set_filter_ip(&catch_ops, (unsigned long)memory_failure, 0, 0);

	return error ? error : register_ftrace_function(&catch_ops);
}

static void __exit catch_exit(void)
{
	unregister_ftrace_function(&catch_ops);
}

module_init(catch_init);
module_exit(catch_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("hears of a failed page before Linux deals with it");
