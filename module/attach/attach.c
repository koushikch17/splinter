/* In place of main.c when the shell attaches to a virtax_host that runs: knows its build, finds its records by name. */
#include <linux/fs.h>
#include <linux/kprobes.h>
#include <linux/livepatch.h>
#include <linux/module.h>
#include <linux/random.h>

#include "virtax.h"
#include "made_for.h"		/* VIRTAX_MADE_FOR: the build ID of the same source, built on this server */

u64 virtax_random(void)
{
	return get_random_u64();
}

extern void *virtax_state_places[] __asm__("virtax_state_at");
extern struct mutex *virtax_at_mutex;
int virtax_attach_start(void);
void virtax_attach_end(void);
void *virtax_stock(const char *name);

#define C(name) { "virtax_" #name, (void **)&virtax_at_##name }
static const struct { const char *name; void **to; } places[] = {
/*STATE*/	C(taking), C(held), C(writing), C(zero), C(mount), C(away_work_queue), C(away_room_queue), C(away_generation), C(away_kicked),
	C(away_flushing), C(away_writers), C(away_full), C(kept_lock), C(kept), C(mutex),
	{ "virtax_memory_vm_operations", (void **)&virtax_at_faults },
};
static unsigned long (*lookup)(const char *name);

/* A function or a variable of the virtax_host that is loaded now. */
void *virtax_stock(const char *name)
{
	char full[128];

	snprintf(full, sizeof(full), "virtax_host:%s", name);
	return (void *)lookup(full);
}

/* The records are where this was compiled to find them only if the module that runs is the very build that this was made for. */
static int same_build(void)
{
	static const u8 made_for[20] = { VIRTAX_MADE_FOR };
	struct file *file = filp_open("/sys/module/virtax_host/notes/.note.gnu.build-id", O_RDONLY, 0);
	u8 note[36] = {};		/* three sizes, "GNU", the ID */
	loff_t at = 0;
	ssize_t got;

	if (IS_ERR(file)) {
		pr_err("virtax_attach: the build of the virtax_host that runs cannot be read (%ld). Nothing was changed\n", PTR_ERR(file));
		return PTR_ERR(file);
	}
	got = kernel_read(file, note, sizeof(note), &at);
	filp_close(file, NULL);
	if (got == sizeof(note) && !memcmp(note + 16, made_for, sizeof(made_for)))
		return 0;
	pr_err("virtax_attach: the virtax_host that runs is build %20phN, this was made for %20phN. Nothing was changed\n", note + 16, made_for);
	return -ENOEXEC;
}

static int __init attach_init(void)
{
	struct kprobe probe = { .symbol_name = "kallsyms_lookup_name" };
	int at, error = register_kprobe(&probe);
	struct module *host;

	if (error)
		return error;
	lookup = (void *)probe.addr;
	unregister_kprobe(&probe);
	host = virtax_stock("__this_module");
	if (!host || !try_module_get(host))	/* only until the patch is on: virtax must be able to unload its module */
		return -ENODEV;
	error = same_build();
	for (at = 0; !error && at < ARRAY_SIZE(places); at++)
		if (!(*places[at].to = virtax_stock(places[at].name))) {
			pr_err("virtax_attach: no %s in the module that runs\n", places[at].name);
			error = -ENOENT;
		}
	if (!error)
		error = virtax_attach_start();
	module_put(host);
	return error;
}

/* Linux comes here only once the patch is off and no task is in this code. */
static void __exit attach_exit(void)
{
	virtax_attach_end();
}
module_init(attach_init);
module_exit(attach_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("virtax: a shell for a virtax_host that runs, whose code can then be replaced");
MODULE_INFO(livepatch, "Y");
