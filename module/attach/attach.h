/* The end of shell.c when it is attached: Linux's live patching sends stock's ways in to the shell. */
#include <linux/delay.h>
#include <linux/livepatch.h>
#include <linux/rcupdate.h>

int virtax_attach_start(void);
void virtax_attach_end(void);
void *virtax_stock(const char *name);
static int before_patch(struct klp_object *object);
static void before_off(struct klp_object *object);

static struct klp_func funcs[] = {
#define STOCK_PATCH(type, name, ours, takes, gives) { .old_name = #name, .new_func = ours },
	STOCK_WAYS(STOCK_PATCH) { }
};
static struct klp_object objects[] = {
	{ .name = "virtax_host", .funcs = funcs, .callbacks = { .pre_patch = before_patch, .pre_unpatch = before_off } }, { }
};
static struct klp_patch patch = { .mod = THIS_MODULE, .objs = objects };

/* Stock's own, so that no worker of Linux is ever on its way out of this module. */
DEFINE_STATIC_CALL_NULL(stock_parallel, virtax_parallel);
void virtax_parallel(void (*run)(void *context, u32 part, u32 parts), void *context, u32 parts)
{
	static_call(stock_parallel)(run, context, parts);
}

/* Whether every task takes the shell's way in. */
static bool virtax_attached(void)
{
	int at;

	for (at = 0; funcs[at].old_name; at++)
		if (!funcs[at].patched || funcs[at].transition)
			return false;
	return patch.enabled && !left;
}

static bool early;
module_param(early, bool, 0600);
MODULE_PARM_DESC(early, "the code may change before every task takes the shell's way in: for tasks that wait in stock for ever. The repair still may not");

/* Until then some tasks run stock's code beside the current brain, on the same records under the same locks, as in any swap. */
static bool virtax_may_swap(void)
{
	return virtax_attached() || (READ_ONCE(early) && READ_ONCE(patch.enabled) && !left);
}

/* Under `swapping`. */
static void disarm(void)
{
	if (armed) {
		WRITE_ONCE(virtax_minds, false);	/* first: a page that fails once nobody hears of it is treated as stock does */
		virtax_repair_exit();
	}
	armed = false;
}

/*
 * Failures are heard of first. Then, under the big lock, the pages are counted
 * that failed earlier, and from that moment on a failed page is given to
 * nobody. With such a page there already nothing begins: stock lets machines
 * read it, and they would end here.
 */
static int arm(void)
{
	u64 failed;
	int error = virtax_repair_start();

	if (error)
		return error;
	virtax_lock();
	failed = virtax_repair_failed_before();
	WRITE_ONCE(virtax_minds, !failed);
	virtax_unlock();
	if (!failed)
		return 0;
	virtax_repair_exit();
	pr_err("virtax_attach: %llu pages of the machines' memory failed before. They are not protected\n", failed);
	return -EHWPOISON;
}

static int arm_set(const char *value, const struct kernel_param *param)
{
	bool on;
	int error = kstrtobool(value, &on);

	if (error)
		return error;
	mutex_lock(&swapping);
	if (on && left)
		error = -ENODEV;
	else if (on && !armed)
		error = !virtax_attached() || state != IDLE || current_seat() == &stock_seat ? -EBUSY : arm();
	else if (!on)
		disarm();
	if (!error)
		armed = on;
	mutex_unlock(&swapping);
	return error;
}
static const struct kernel_param_ops arm_ops = { .set = arm_set, .get = param_get_bool };
module_param_cb(arm, &arm_ops, &armed, 0600);
MODULE_PARM_DESC(arm, "1: memory is protected from here on. Only once all calls go through the shell and stock's own code is out of play");

/* For the repair's numbers, which anybody may read at any time. Lock order: klp_mutex, swapping, virtax's big lock. */
bool virtax_records_lock(void)
{
	mutex_lock(&swapping);
	if (!left && READ_ONCE(patch.enabled)) {	/* not before the records are found, not after virtax has gone */
		virtax_lock();
		return true;
	}
	mutex_unlock(&swapping);
	return false;
}

void virtax_records_unlock(void)
{
	virtax_unlock();
	mutex_unlock(&swapping);
}

module_param(left, bool, 0444);
MODULE_PARM_DESC(left, "virtax unloaded the virtax_host that this was made for. What was loaded since runs its own code");

/*
 * virtax unloads its module: no machine is left, and its thread ends first.
 * The repair lets go of the layers before they are freed, and from here on the
 * shell only passes calls on.
 */
static void away_stop(void)
{
	mutex_lock(&swapping);
	disarm();
	while (state != IDLE) {			/* nobody is in any brain but the thread, and that is told to leave */
		if (state != UNDOING)
			turn_back("gone");
		mutex_unlock(&swapping);
		msleep(1);
		flush_delayed_work(&stepping);
		mutex_lock(&swapping);
	}
	left = true;
	if (current_seat() != &stock_seat) {
		ending = "gone";
		make_current(&stock_seat);
		state = UNDOING;
	}
	while (state != IDLE) {
		mutex_unlock(&swapping);
		mod_delayed_work(system_unbound_wq, &stepping, 0);
		flush_delayed_work(&stepping);
		msleep(1);
		mutex_lock(&swapping);
	}
	mutex_unlock(&swapping);
	stock_virtax_away_stop();
}

static int find_stock(void)
{
	unsigned long at;

#define STOCK_SET(type, name, ours, takes, gives)					\
	at = (unsigned long)virtax_stock(#name);					\
	if (!at)									\
		return -ENOENT;								\
	static_call_update(to_##name, (typeof(&shape_##name))(at + MCOUNT_INSN_SIZE));
	STOCK_WAYS(STOCK_SET)
	at = (unsigned long)virtax_stock("virtax_parallel");
	if (!at)
		return -ENOENT;
	static_call_update(stock_parallel, (typeof(&virtax_parallel))at);
	stock_memory_operations = virtax_stock("virtax_memory_operations");
	return stock_memory_operations ? 0 : -ENOENT;
}

/* Linux calls this when the patch goes on, and again each time a virtax_host is loaded while it is on. */
static int before_patch(struct klp_object *object)
{
	return find_stock();
}

/* Somebody takes the patch off. What only works when every call comes through here ends before the first task leaves. */
static void before_off(struct klp_object *object)
{
	mutex_lock(&swapping);
	if (armed)
		pr_warn("virtax_attach: the patch was taken off with the repair on. It is off now\n");
	disarm();
	mutex_unlock(&swapping);
}

int virtax_attach_start(void)
{
	return klp_enable_patch(&patch);
}

void virtax_attach_end(void)
{
	virtax_switch_exit();
	virtax_repair_forget();
	synchronize_rcu_tasks();		/* a task that was stopped by another on its last steps out of here has made them */
}
