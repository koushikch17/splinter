#include <linux/fs.h>
#include <linux/kprobes.h>
#include <linux/livepatch.h>
#include <linux/module.h>
#include <linux/percpu.h>
#include <linux/random.h>

static bool to_stock;
module_param(to_stock, bool, 0644);
static DEFINE_PER_CPU(u64 [WAYS], calls);
static DEFINE_PER_CPU(u64 [WAYS], back);

/*GENERATED*/

u64 virtax_random(void) { return get_random_u64(); }

static void (*stock_parallel)(void (*run)(void *context, u32 part, u32 parts), void *context, u32 parts);
void virtax_parallel(void (*run)(void *context, u32 part, u32 parts), void *context, u32 parts)
{
	stock_parallel(run, context, parts);
}

/* virtax's own unloading of its module: the repair lets go first. Then stock's own code, past the traced call. */
static void (*stock_stop)(void);
static void new_virtax_away_stop(void);
static int before_patch(struct klp_object *obj);
static struct klp_object objs[] = { { .name = "virtax_host", .funcs = funcs, .callbacks = { .pre_patch = before_patch } }, { } };
static struct klp_patch patch = { .mod = THIS_MODULE, .objs = objs };

static int show(char *to, const struct kernel_param *p)
{
	u64 __percpu *from = p->arg ? back : calls;
	int at = 0, i, cpu;

	for (i = 0; i < WAYS; i++) {
		u64 sum = 0;
		for_each_possible_cpu(cpu)
			sum += per_cpu_ptr(from, cpu)[i];
		at += sysfs_emit_at(to, at, "%s=%llu ", funcs[i].old_name + 7, sum);
	}
	return at + sysfs_emit_at(to, at, "\n");
}
static const struct kernel_param_ops ops = { .get = show };
module_param_cb(calls, &ops, NULL, 0444);
module_param_cb(back, &ops, (void *)1, 0444);

static unsigned long (*lookup)(const char *name);
static struct module *host;
static bool hold, left;
module_param(hold, bool, 0444);
MODULE_PARM_DESC(hold, "keep virtax_host from being unloaded while this is in place");

static void *find(const char *name)
{
	char full[128];

	snprintf(full, sizeof(full), "virtax_host:%s", name);
	return (void *)lookup(full);
}

void __weak virtax_repair_start(void) { }
void __weak virtax_repair_exit(void) { }
static bool armed;
/* only once no task is in stock's code: from then on every merge and eviction tells the repair */
static int arm_set(const char *v, const struct kernel_param *p)
{
	bool on;
	int error = kstrtobool(v, &on);

	if (on && left)
		return -ENODEV;
	if (error || on == armed)
		return error;
	if (on && (patch.forced || !patch.enabled))
		return -EBUSY;
	armed = on;
	if (on)
		virtax_repair_start();
	else
		virtax_repair_exit();
	return 0;
}
static const struct kernel_param_ops arm_ops = { .set = arm_set, .get = param_get_bool };
module_param_cb(arm, &arm_ops, &armed, 0600);

static const char expect[] = "@EXPECT@";
static int same_build(void)
{
	struct file *file = filp_open("/sys/module/virtax_host/notes/.note.gnu.build-id", O_RDONLY, 0);
	u8 note[36];
	loff_t at = 0;
	ssize_t got;

	if (IS_ERR(file))
		return PTR_ERR(file);
	got = kernel_read(file, note, sizeof(note), &at);
	filp_close(file, NULL);
	if (got == sizeof(note) && !memcmp(note + 16, expect, 20))
		return 0;
	pr_err("take: the running virtax_host is build %20phN, and this was made for %20phN: nothing is changed\n", note + 16, expect);
	return -EINVAL;
}

static bool in_place;
module_param(left, bool, 0444);
MODULE_PARM_DESC(left, "virtax unloaded the module this was made for: what is loaded since runs its own code");

static void new_virtax_away_stop(void)
{
	if (armed) {
		armed = false;
		virtax_repair_exit();
	}
	WRITE_ONCE(to_stock, true);
	left = true;
	stock_stop();
}

/* The kernel calls this at the attach, and again when a virtax_host is loaded after ours went: then we only pass calls on. */
static int before_patch(struct klp_object *obj)
{
	int i;

	if (!in_place)
		return 0;
	for (i = 0; i < WAYS; i++) {
		void *at = find(funcs[i].old_name);

		if (!at)
			return -ENOENT;
		*stock[i] = at + MCOUNT_INSN_SIZE;
	}
	stock_stop = find("virtax_away_stop") + MCOUNT_INSN_SIZE;
	WRITE_ONCE(to_stock, true);
	return 0;
}

static int __init take_init(void)
{
	struct kprobe probe = { .symbol_name = "kallsyms_lookup_name" };
	int i, error = register_kprobe(&probe);

	if (error)
		return error;
	lookup = (void *)probe.addr;
	unregister_kprobe(&probe);
	error = same_build();
	if (error)
		return error;
	for (i = 0; i < ARRAY_SIZE(state); i++)
		if (!(*state[i].to = find(state[i].name))) {
			pr_err("take: no %s in the running module\n", state[i].name);
			return -ENOENT;
		}
	for (i = 0; i < WAYS; i++) {
		void *at = find(funcs[i].old_name);
		if (!at)
			return -ENOENT;
		*stock[i] = at + MCOUNT_INSN_SIZE;	/* past the traced call: the old code itself */
	}
	stock_parallel = find("virtax_parallel");
	stock_stop = find("virtax_away_stop") + MCOUNT_INSN_SIZE;
	host = find("__this_module");
	if (!stock_parallel || !host || (hold && !try_module_get(host)))
		return -ENOENT;
	error = klp_enable_patch(&patch);
	if (error && hold)
		module_put(host);
	in_place = !error;
	pr_info("take @TAG@: %d\n", error);
	return error;
}

static void __exit take_exit(void)
{
	if (hold)
		module_put(host);
}
module_init(take_init);
module_exit(take_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("a test: takes over a virtax_host that runs");
MODULE_INFO(livepatch, "Y");
