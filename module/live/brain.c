/* What a brain offers to the shell. It is in the shell too, for the brain built in. */
#include <linux/module.h>

#include "virtax.h"
#include "abi.h"

static bool leaving;

bool virtax_brain_leaving(void)
{
	return smp_load_acquire(&leaving);
}

/*
 * In place of virtax_away_wait, where a fault or a write waits for room with
 * no limit: a brain that leaves waits no more. Its caller comes back in the
 * current brain. `seen` was read before, so a brain told to leave after this
 * look wakes the wait.
 */
int virtax_brain_wait(u64 seen)
{
	smp_rmb();
	return virtax_brain_leaving() ? -EINTR : virtax_away_wait(seen);
}

const struct virtax_brain virtax_this_brain = {
	.size = sizeof(struct virtax_brain),
	.abi = VIRTAX_ABI,
	.rules = VIRTAX_RULES,
#ifdef VIRTAX_LOADABLE
	.owner = THIS_MODULE,
#endif
	.leaving = &leaving,
	.control = &virtax_brain_control,
	.memory = &virtax_brain_memory,
	.storage = &virtax_brain_storage,
	.faults = &virtax_brain_faults,
	.away_work = virtax_away_work,
	.away_flush = virtax_away_flush,
	.away_listed = virtax_away_listed,
	.layouts = { &virtax_layout_zig, &virtax_layout_store, &virtax_layout_taken, &virtax_layout_handle },
};

#ifdef VIRTAX_LOADABLE
#ifdef VIRTAX_TEST_HOOKS
#error "virtax's test hooks are parameters of virtax_host, so they work in the brain built in and not in one that is loaded"
#endif
static int __init virtax_brain_init(void)
{
	return virtax_brain_offer(&virtax_this_brain);
}

/* Linux comes here only when the brain is not in play: the shell holds the module as long as it is. */
static void __exit virtax_brain_exit(void)
{
	virtax_brain_withdraw(&virtax_this_brain);
}

module_init(virtax_brain_init);
module_exit(virtax_brain_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("virtax: a brain for virtax_host, which can take over while machines run");
#endif
