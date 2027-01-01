/* In place of main.c when the shell attaches to a virtax_host that runs: finds its records, by name. */
#include <linux/kprobes.h>
#include <linux/livepatch.h>
#include <linux/module.h>
#include <linux/random.h>

#include "virtax.h"

u64 virtax_random(void)
{
	return get_random_u64();
}

extern void *virtax_state_places[] __asm__("virtax_state_at");
extern struct mutex *virtax_at_mutex;
int virtax_attach_start(void *(*find)(const char *name));

#define C(name) { "virtax_" #name, (void **)&virtax_at_##name }
static const struct { const char *name; void **to; } places[] = {
/*STATE*/	C(taking), C(held), C(writing), C(zero), C(mount), C(away_work_queue), C(away_room_queue), C(away_generation), C(away_kicked),
	C(away_flushing), C(away_writers), C(away_full), C(kept_lock), C(kept), C(mutex),
	{ "virtax_memory_vm_operations", (void **)&virtax_at_faults },
};
static unsigned long (*lookup)(const char *name);
static struct module *host;

static void *find(const char *name)
{
	char full[128];

	snprintf(full, sizeof(full), "virtax_host:%s", name);
	return (void *)lookup(full);
}

static int __init attach_init(void)
{
	struct kprobe probe = { .symbol_name = "kallsyms_lookup_name" };
	int at, error = register_kprobe(&probe);

	if (error)
		return error;
	lookup = (void *)probe.addr;
	unregister_kprobe(&probe);
	for (at = 0; at < ARRAY_SIZE(places); at++)
		if (!(*places[at].to = find(places[at].name))) {
			pr_err("virtax_attach: no %s in the module that runs\n", places[at].name);
			return -ENOENT;
		}
	host = find("__this_module");
	if (!host || !try_module_get(host))
		return -ENOENT;
	error = virtax_attach_start(find);
	if (error)
		module_put(host);
	return error;
}

/* Linux comes here only once the patch is off and no task is in this code. */
static void __exit attach_exit(void)
{
	virtax_switch_exit();
	module_put(host);
}
module_init(attach_init);
module_exit(attach_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("virtax: a shell for a virtax_host that runs, whose code can then be replaced");
MODULE_INFO(livepatch, "Y");
