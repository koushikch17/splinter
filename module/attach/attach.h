/* The end of shell.c when it is attached: Linux's live patching sends stock's ways in to the shell. */
#include <linux/kprobes.h>
#include <linux/livepatch.h>

static struct klp_func funcs[] = {
	{ .old_name = "virtax_memory_fault", .new_func = memory_fault },
	{ .old_name = "virtax_memory_mkwrite", .new_func = memory_mkwrite },
	{ .old_name = "virtax_memory_open", .new_func = memory_open },
	{ .old_name = "virtax_memory_release", .new_func = memory_release },
	{ .old_name = "virtax_memory_unlocked_ioctl", .new_func = memory_ioctl },
	{ .old_name = "virtax_memory_mmap", .new_func = memory_mmap },
	{ .old_name = "virtax_control_unlocked_ioctl", .new_func = control_ioctl },
	{ .old_name = "virtax_storage_device_open", .new_func = storage_open },
	{ .old_name = "virtax_storage_release", .new_func = storage_release },
	{ .old_name = "virtax_storage_unlocked_ioctl", .new_func = storage_ioctl },
	{ .old_name = "virtax_storage_read", .new_func = storage_read },
	{ .old_name = "virtax_storage_write", .new_func = storage_write },
	{ .old_name = "virtax_away_work", .new_func = brain_away_work },
	{ .old_name = "virtax_away_flush", .new_func = brain_away_flush },
	{ .old_name = "virtax_away_listed", .new_func = brain_away_listed },
	{ }
};
static void *const stock[] = {
	&stock_faults.fault, &stock_faults.page_mkwrite, &stock_memory.open, &stock_memory.release, &stock_memory.unlocked_ioctl, &stock_memory.mmap,
	&stock_control.unlocked_ioctl, &stock_storage.open, &stock_storage.release, &stock_storage.unlocked_ioctl, &stock_storage.read, &stock_storage.write,
	&stock_brain.away_work, &stock_brain.away_flush, &stock_brain.away_listed,
};
static void before_off(struct klp_object *object);
static struct klp_object objects[] = { { .name = "virtax_host", .funcs = funcs, .callbacks = { .pre_unpatch = before_off } }, { } };
static struct klp_patch patch = { .mod = THIS_MODULE, .objs = objects };

/* Whether every task takes the shell's way in. */
static bool virtax_attached(void)
{
	int at;

	for (at = 0; funcs[at].old_name; at++)
		if (!funcs[at].patched || funcs[at].transition)
			return false;
	return patch.enabled;
}

static int arm_set(const char *value, const struct kernel_param *param)
{
	bool on;
	int error = kstrtobool(value, &on);

	if (error)
		return error;
	mutex_lock(&swapping);
	if (on == armed)
		error = 0;
	else if (on && (!virtax_attached() || state != IDLE || current_seat() == &stock_seat))
		error = -EBUSY;
	else if (on)
		virtax_repair_start();
	else
		virtax_repair_exit();
	if (!error)
		armed = on;
	mutex_unlock(&swapping);
	return error;
}
static const struct kernel_param_ops arm_ops = { .set = arm_set, .get = param_get_bool };
module_param_cb(arm, &arm_ops, &armed, 0600);
MODULE_PARM_DESC(arm, "1: memory is protected from here on. Only once all calls go through the shell and stock's own code is out of play");

/* Linux calls this before the first task goes back to stock's own ways in. From then on nobody tells the repair what leaves, so it must be off. */
static void before_off(struct klp_object *object)
{
	mutex_lock(&swapping);
	if (armed)
		virtax_repair_exit();
	armed = false;
	mutex_unlock(&swapping);
}

/* Finds stock's functions and sets the hooks. The places of its records were filled before. */
int virtax_attach_start(void *(*find)(const char *name));
int virtax_attach_start(void *(*find)(const char *name))
{
	int at;

	stock_memory_operations = find("virtax_memory_operations");
	if (!stock_memory_operations)
		return -ENOENT;
	for (at = 0; funcs[at].old_name; at++) {
		void *code = find(funcs[at].old_name);

		if (!code)
			return -ENOENT;
		*(void **)stock[at] = code + MCOUNT_INSN_SIZE;		/* past the call that Linux changes */
	}
	return klp_enable_patch(&patch);
}
