/* The end of shell.c when it is attached: Linux's live patching sends stock's ways in to the shell. */
#include <linux/delay.h>
#include <linux/kprobes.h>
#include <linux/livepatch.h>
#include <linux/notifier.h>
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

/* After `force` Linux says that every task changed over, while some still run stock. It tells nobody, so its own function is watched. */
static bool forced;
static int force_seen(struct kprobe *probe, struct pt_regs *registers)
{
	WRITE_ONCE(forced, true);
	return 0;
}
static struct kprobe force_probe = { .symbol_name = "klp_force_transition", .pre_handler = force_seen };

/* Whether every call of every task comes through the shell. */
static bool virtax_may_swap(void)
{
	int at;

	for (at = 0; funcs[at].old_name; at++)
		if (!funcs[at].patched || funcs[at].transition)
			return false;
	return patch.enabled && !READ_ONCE(forced) && !left;
}

static int whole_get(char *buffer, const struct kernel_param *param)
{
	bool whole;

	mutex_lock(&swapping);
	whole = virtax_may_swap();
	mutex_unlock(&swapping);
	return sysfs_emit(buffer, "%c\n", whole ? 'Y' : 'N');
}
static const struct kernel_param_ops whole_ops = { .get = whole_get };
module_param_cb(whole, &whole_ops, NULL, 0444);
MODULE_PARM_DESC(whole, "whether every call of every task comes through here. Only then the code may change and the repair may start");

/* Under the big lock: a page that is marked as failed and that the disk does not have yet. */
static bool marked_on_the_way(void)
{
	bool found = false;
	u32 at;

	spin_lock(&virtax_kept_lock);
	for (at = 0; at < VIRTAX_KEPT && !found; at++)
		found = virtax_kept[at].page && PageHWPoison(virtax_kept[at].page);
	spin_unlock(&virtax_kept_lock);
	return found;
}

/*
 * Under `swapping`. From the moment that `minds` is off a failed page is
 * treated as stock does, and stock reads it. One that failed on its way to
 * disk may hold nothing any more: who asks for it gets the file's copy, but
 * only while `minds` is on. So that waits until the disk has it. Then failures
 * are no longer heard of. With `must` it ends also when the disk takes too
 * long: somebody takes the code away from under the repair.
 */
#define ON_THE_WAY_MS 10000
static int disarm(bool must)
{
	unsigned long end = jiffies + msecs_to_jiffies(ON_THE_WAY_MS);
	bool late, waits;

	while (armed) {
		late = time_after(jiffies, end);
		virtax_lock();
		waits = marked_on_the_way();
		if (!waits || (late && must))
			WRITE_ONCE(virtax_minds, false);
		virtax_unlock();
		if (waits && late) {
			pr_err("virtax_attach: the disk does not take a page that failed on its way there. %s\n",
			       must ? "Who asks for it now may read something wrong" : "The repair stays on");
			if (!must)
				return -EBUSY;
		}
		if (!waits || late) {
			virtax_repair_exit();
			armed = false;
			break;
		}
		atomic_set(&virtax_away_flushing, 1);
		wake_up(&virtax_away_work_queue);
		msleep(20);
	}
	return 0;
}

/* Another live patch is there. One that replaces all others takes ours off and calls nothing of ours. */
static int others;
module_param(others, int, 0444);
MODULE_PARM_DESC(others, "other live patches that were loaded since. While there is one the repair is off");

static int module_comes(struct notifier_block *block, unsigned long what, void *module)
{
	if (module == THIS_MODULE || !is_livepatch_module(module) || (what != MODULE_STATE_COMING && what != MODULE_STATE_GOING))
		return NOTIFY_DONE;
	mutex_lock(&swapping);
	others = max(others + (what == MODULE_STATE_COMING ? 1 : -1), 0);
	if (what == MODULE_STATE_COMING && armed) {		/* it has not begun: every call still comes through here */
		pr_warn("virtax_attach: another live patch, %s, is loaded and may take ours off. The repair is off now\n", module_name((struct module *)module));
		disarm(true);
	}
	mutex_unlock(&swapping);
	return NOTIFY_DONE;
}
static struct notifier_block module_notifier = { .notifier_call = module_comes };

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
		error = !virtax_may_swap() || others || state != IDLE || current_seat() == &stock_seat ? -EBUSY : arm();
	else if (!on)
		error = disarm(false);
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
	if (!left && READ_ONCE(objects[0].patched)) {	/* not before the records are found, not after virtax has gone */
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
	disarm(true);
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

/* Stock is entered just past the 5 bytes that Linux keeps free at the start of each function: a call, or nothing. With
 * anything else there, as in a Linux with IBT, that place would be in the middle of an instruction. */
static bool begins_free(unsigned long at)
{
	const u8 *byte = (const u8 *)at;

	return byte[0] == 0xe8 || !memcmp(byte, "\x0f\x1f\x44\x00\x00", MCOUNT_INSN_SIZE);
}

static int find_stock(void)
{
	unsigned long at;

#define STOCK_SET(type, name, ours, takes, gives)					\
	at = (unsigned long)virtax_stock(#name);					\
	if (!at)									\
		return -ENOENT;								\
	if (!begins_free(at)) {								\
		pr_err("virtax_attach: %s begins with %5ph, where a call must be. Nothing was changed\n", #name, (void *)at);	\
		return -ENOEXEC;							\
	}										\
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
	disarm(true);
	mutex_unlock(&swapping);
}

int virtax_attach_start(void)
{
	int error = register_module_notifier(&module_notifier);

	if (error)
		return error;
	error = register_kprobe(&force_probe);
	if (!error) {
		error = klp_enable_patch(&patch);
		if (!error)
			return 0;
		unregister_kprobe(&force_probe);
	}
	unregister_module_notifier(&module_notifier);
	return error;
}

void virtax_attach_end(void)
{
	unregister_kprobe(&force_probe);
	unregister_module_notifier(&module_notifier);
	virtax_switch_exit();
	virtax_repair_forget();
	synchronize_rcu_tasks();		/* a task that was stopped by another on its last steps out of here has made them */
}
