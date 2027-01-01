/*
 * The shell: the part of the module that stays. Linux holds pointers only to
 * what is here. Each call goes on to the current brain, and a new brain can
 * take over while machines run.
 *
 * A swap sets the pointer first, so new calls go to the new brain at once.
 * Calls that are still inside the old one finish there. Meanwhile both work
 * on the same records under the same locks. SRCU says when the old brain is
 * empty. If that takes longer than limit_ms, the old brain comes back. Then
 * the swap is over once the calls of both have ended, however long one takes.
 *
 *	idle ----> draining ----> trial ----> idle	the new brain stays
 *		       |	    |
 *		       +-> undoing <+			the old brain is back
 *
 * A brain on trial is watched, too: see the gate.
 */
#include <linux/hash.h>
#include <linux/highmem.h>
#include <linux/jiffies.h>
#include <linux/kthread.h>
#include <linux/ktime.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/percpu.h>
#include <linux/rwsem.h>
#include <linux/sched/signal.h>
#include <linux/slab.h>
#include <linux/srcu.h>
#include <linux/sysfs.h>
#include <linux/workqueue.h>
#include <linux/xarray.h>

#include "virtax.h"
#include "abi.h"

/* The lasting state of the brains' C files, and what they need of lock.c, heap.c and parallel.c. */
#define E(name) EXPORT_SYMBOL_GPL(name)
DEFINE_MUTEX(virtax_taking); E(virtax_taking);
atomic64_t virtax_held = ATOMIC64_INIT(0); E(virtax_held);
atomic64_t virtax_writing = ATOMIC64_INIT(0); E(virtax_writing);
struct page *virtax_zero; E(virtax_zero);
struct vfsmount *virtax_mount; E(virtax_mount);
DECLARE_WAIT_QUEUE_HEAD(virtax_away_work_queue); E(virtax_away_work_queue);
DECLARE_WAIT_QUEUE_HEAD(virtax_away_room_queue); E(virtax_away_room_queue);
atomic64_t virtax_away_generation = ATOMIC64_INIT(0); E(virtax_away_generation);
atomic_t virtax_away_kicked = ATOMIC_INIT(0); E(virtax_away_kicked);
atomic_t virtax_away_flushing = ATOMIC_INIT(0); E(virtax_away_flushing);
atomic_t virtax_away_writers = ATOMIC_INIT(0); E(virtax_away_writers);
atomic_t virtax_away_full = ATOMIC_INIT(0); E(virtax_away_full);
DEFINE_SPINLOCK(virtax_kept_lock); E(virtax_kept_lock);
struct virtax_kept_slot virtax_kept[VIRTAX_KEPT]; E(virtax_kept);
E(virtax_lock); E(virtax_unlock); E(virtax_buckets_new); E(virtax_buckets_free); E(virtax_bucket_lock);
E(virtax_bucket_unlock); E(virtax_full_barrier); E(virtax_nap); E(virtax_alloc); E(virtax_free);
E(virtax_copy_to_user); E(virtax_refuse_runs_buffer); E(virtax_random); E(virtax_parallel);

/* Locks that outlive a brain are made here: Linux's lock checker keeps a pointer to where a lock was made. */
void virtax_store_locks(struct xarray *pages, spinlock_t *emptying)
{
	xa_init(pages);
	spin_lock_init(emptying);
}
E(virtax_store_locks);

void virtax_handle_lock(struct rw_semaphore *finishing)
{
	init_rwsem(finishing);
}
E(virtax_handle_lock);

/* The ways into a brain. Calls are counted by them. */
#define VIRTAX_ORDERS 16		/* the orders of the control device: 1 to 16 */
enum way {
	FAULT, MKWRITE, MMAP, MEMORY_OPEN, MEMORY_RELEASE, TAKE, RELEASE, SEAL, CONTROL, CONTROL_LAST = CONTROL + VIRTAX_ORDERS - 1,
	STORAGE_OPEN, STORAGE_RELEASE, OUTGOING, INCOMING, PAGES, FINISH, STORAGE_READ, STORAGE_WRITE,
	AWAY_WORK, AWAY_FLUSH, AWAY_LISTED, UNKNOWN, WAYS,
};
static const char *const way_names[WAYS] = {
	[FAULT] = "fault", [MKWRITE] = "mkwrite", [MMAP] = "mmap", [MEMORY_OPEN] = "memory_open", [MEMORY_RELEASE] = "memory_release",
	[TAKE] = "take", [RELEASE] = "release", [SEAL] = "seal", [STORAGE_OPEN] = "storage_open", [STORAGE_RELEASE] = "storage_release",
	[OUTGOING] = "outgoing", [INCOMING] = "incoming", [PAGES] = "pages", [FINISH] = "finish", [STORAGE_READ] = "storage_read",
	[STORAGE_WRITE] = "storage_write", [AWAY_WORK] = "away_work", [AWAY_FLUSH] = "away_flush", [AWAY_LISTED] = "away_listed",
	[UNKNOWN] = "unknown",		/* the control device's orders are written as control_N */
};

/* A brain's place in the shell. The shell owns it, so its counts need nothing of the brain's own. */
struct seat {
	struct list_head list;
	const struct virtax_brain *brain;
	u64 __percpu *calls;
};
static DEFINE_PER_CPU(u64 [WAYS], built_in_calls);
static struct list_head seats;
static struct seat built_in = { .list = { &seats, &seats }, .brain = &virtax_this_brain, .calls = built_in_calls };
static struct list_head seats = { &built_in.list, &built_in.list };

static struct seat __rcu *now = RCU_INITIALIZER(&built_in);
DEFINE_STATIC_SRCU(inside);

#define IN_BRAIN(type, way, call) ({						\
	int reading = srcu_read_lock(&inside);					\
	const struct seat *seat = srcu_dereference(now, &inside);		\
	const struct virtax_brain *brain = seat->brain;				\
	type answer;								\
										\
	this_cpu_inc(seat->calls[way]);						\
	answer = (call);							\
	srcu_read_unlock(&inside, reading);					\
	answer; })

/*
 * The gate. Only the shell maps pages. While a brain is on trial, each page
 * it hands to a machine is looked at first (gate.c). A wrong one is never
 * mapped: the fault ends with nothing done, the old brain is put back, and
 * the machine's next try goes there.
 */
extern const char virtax_gate_unsure[];
bool virtax_gate_same(struct page *page, struct page *other);
const char *virtax_gate_judge(void *memory, u64 offset, struct page *page, bool write, void *table, u32 bucket, int own, struct page **right);
int virtax_gate_before(void *memory, u64 offset, void *table, u32 bucket);
bool virtax_gate_nowhere(void *memory, u64 offset);
static void look_now(void);

static const struct seat *tried;	/* the brain on trial, from the order until the swap is over */
static const char *caught;		/* the first thing found wrong in this trial */
static const char *wrong = "nothing";	/* and the last one ever */
static atomic64_t pages_checked, pages_unsure, pages_wrong;
static bool check_always;
module_param(check_always, bool, 0644);
MODULE_PARM_DESC(check_always, "look at each page also without a trial, and only count what is wrong");
static bool check_trial = true;
module_param(check_trial, bool, 0644);
MODULE_PARM_DESC(check_trial, "look at each page that a brain on trial maps, and go back at the first wrong one");

bool virtax_gate_same(struct page *page, struct page *other)
{
	void *one = kmap_local_page(page), *two = kmap_local_page(other);
	bool same = !memcmp(one, two, PAGE_SIZE);

	kunmap_local(two);
	kunmap_local(one);
	return same;
}

/*
 * A fault that is looked at. The locks are the shell's, so it sees when the
 * fault locks its page, and looks at what is there before the brain acts.
 */
struct look {
	struct hlist_node node;
	struct task_struct *task;
	void *memory, *table;			/* table and bucket: the lock it holds, or NULL */
	u64 offset;
	u32 bucket;
	int own;
};
#define LOOKS 256
static struct { spinlock_t lock; struct hlist_head list; } looks[LOOKS] = { [0 ... LOOKS - 1] = { .lock = __SPIN_LOCK_UNLOCKED(looks.lock) } };
static atomic_t looking;

static struct look *look_of(struct task_struct *task)
{
	u32 at = hash_ptr(task, ilog2(LOOKS));
	struct look *look;

	if (likely(!atomic_read(&looking)))
		return NULL;
	spin_lock(&looks[at].lock);
	hlist_for_each_entry(look, &looks[at].list, node)
		if (look->task == task)
			break;
	spin_unlock(&looks[at].lock);
	return look;				/* only its own task takes it away */
}

static bool look_begin(struct look *look, struct vm_fault *vmf)
{
	u32 at = hash_ptr(current, ilog2(LOOKS));

	if (likely(!READ_ONCE(check_always) && !(READ_ONCE(tried) && READ_ONCE(check_trial))) || look_of(current))
		return false;
	*look = (struct look){ .task = current, .memory = virtax_taken_memory(vmf->vma->vm_file), .offset = vmf->pgoff, .own = -1 };
	spin_lock(&looks[at].lock);
	hlist_add_head(&look->node, &looks[at].list);
	spin_unlock(&looks[at].lock);
	atomic_inc(&looking);
	return true;
}

static void look_end(struct look *look)
{
	u32 at = hash_ptr(current, ilog2(LOOKS));

	atomic_dec(&looking);
	spin_lock(&looks[at].lock);
	hlist_del(&look->node);
	spin_unlock(&looks[at].lock);
}

/* lock.c calls these with the bucket locked. */
void virtax_gate_locked(struct mutex *table, u32 bucket)
{
	struct look *look = look_of(current);
	int own = look ? virtax_gate_before(look->memory, look->offset, table, bucket) : -1;

	if (own < 0)
		return;
	look->table = table;
	look->bucket = bucket;
	look->own = own;
}

void virtax_gate_unlocking(struct mutex *table, u32 bucket)
{
	struct look *look = look_of(current);

	if (look && look->table == table && look->bucket == bucket)
		look->table = NULL;
}

/* Whether the fault must end here, because the brain on trial did something wrong. */
static bool stopped(const char *why)
{
	bool trial = READ_ONCE(tried) && READ_ONCE(check_trial);

	atomic64_inc(&pages_wrong);
	WRITE_ONCE(wrong, why);
	if (trial && !cmpxchg(&caught, NULL, why))
		look_now();
	return trial;
}

static bool may_map(struct vm_fault *vmf, u64 offset, struct page *page, bool write)
{
	struct look *look = look_of(current);
	struct page *right = NULL;
	const char *why;

	if (likely(!look))
		return true;
	why = virtax_gate_judge(look->memory, offset, page, write, look->table, look->bucket, offset == look->offset ? look->own : -1, &right);
	atomic64_inc(&pages_checked);
	if (!why)
		return true;
	if (why == virtax_gate_unsure) {
		atomic64_inc(&pages_unsure);
		return true;
	}
	if (!stopped(why))
		return true;
	if (right)
		copy_highpage(page, right);	/* the page stays in the machine's layer, and the old brain will map it */
	return false;
}

vm_fault_t virtax_insert(struct vm_fault *vmf, struct page *page, bool write)
{
	if (!may_map(vmf, vmf->pgoff, page, write))
		return VM_FAULT_NOPAGE;
#if VIRTAX_CAN_INSERT
	return vmf_insert_page_mkwrite(vmf, page, write);
#else
	return VM_FAULT_SIGBUS;
#endif
}
E(virtax_insert);

/* A neighbour of the page that was asked for, mapped for reading only. */
bool virtax_insert_near(struct vm_fault *vmf, long offset, struct page *page)
{
	return may_map(vmf, vmf->pgoff + offset, page, false) &&
	       vm_insert_page(vmf->vma, vmf->address + offset * (long)PAGE_SIZE, page) == 0;
}
E(virtax_insert_near);

/* A machine does not survive an error for an answer. A brain on trial gets no second try, the machine does. */
static vm_fault_t answered(const struct seat *seat, struct vm_fault *vmf, vm_fault_t answer)
{
	if (likely(!(answer & VM_FAULT_SIGBUS)) || seat != READ_ONCE(tried) || !READ_ONCE(check_trial) ||
	    virtax_gate_nowhere(virtax_taken_memory(vmf->vma->vm_file), vmf->pgoff) || !stopped("an error for an answer to the machine"))
		return answer;
	return VM_FAULT_NOPAGE;
}

#define LOOKED_AT(way, call) ({							\
	struct look look;							\
	bool begun = look_begin(&look, vmf);					\
	vm_fault_t said = IN_BRAIN(vm_fault_t, way, answered(seat, vmf, call));	\
										\
	if (begun)								\
		look_end(&look);						\
	said; })

static long control_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	unsigned int order = _IOC_NR(command);
	enum way way = order >= 1 && order <= VIRTAX_ORDERS ? CONTROL + order - 1 : UNKNOWN;

	return IN_BRAIN(long, way, brain->control->unlocked_ioctl(file, command, argument));
}

static int memory_open(struct inode *inode, struct file *file)
{
	return IN_BRAIN(int, MEMORY_OPEN, brain->memory->open(inode, file));
}

static int memory_release(struct inode *inode, struct file *file)
{
	return IN_BRAIN(int, MEMORY_RELEASE, brain->memory->release(inode, file));
}

static long memory_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	enum way way = command == VIRTAX_MEMORY_TAKE ? TAKE : command == VIRTAX_MEMORY_RELEASE ? RELEASE :
		       command == VIRTAX_MEMORY_SEAL ? SEAL : UNKNOWN;

	return IN_BRAIN(long, way, brain->memory->unlocked_ioctl(file, command, argument));
}

static int memory_mmap(struct file *file, struct vm_area_struct *vma)
{
	return IN_BRAIN(int, MMAP, brain->memory->mmap(file, vma));
}

static int storage_open(struct inode *inode, struct file *file)
{
	return IN_BRAIN(int, STORAGE_OPEN, brain->storage->open(inode, file));
}

static int storage_release(struct inode *inode, struct file *file)
{
	return IN_BRAIN(int, STORAGE_RELEASE, brain->storage->release(inode, file));
}

static long storage_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	enum way way = command == VIRTAX_STORAGE_OUTGOING ? OUTGOING : command == VIRTAX_STORAGE_INCOMING ? INCOMING :
		       command == VIRTAX_STORAGE_PAGES ? PAGES : command == VIRTAX_STORAGE_FINISH ? FINISH : UNKNOWN;

	return IN_BRAIN(long, way, brain->storage->unlocked_ioctl(file, command, argument));
}

static ssize_t storage_read(struct file *file, char __user *to, size_t count, loff_t *position)
{
	return IN_BRAIN(ssize_t, STORAGE_READ, brain->storage->read(file, to, count, position));
}

/*
 * A write that waits for room in a brain that leaves ends early, with what it
 * has laid so far or -EINTR. The current brain goes on with the rest, so that
 * the writer sees nothing of the swap.
 */
static ssize_t storage_write(struct file *file, const char __user *from, size_t count, loff_t *position)
{
	size_t done = 0;
	ssize_t answer;

	do {
		cond_resched();
		answer = IN_BRAIN(ssize_t, STORAGE_WRITE, brain->storage->write(file, from + done, count - done, position));
		if (answer > 0)
			done += answer;
	} while ((answer > 0 && done < count) || (answer == -EINTR && !fatal_signal_pending(current)));
	return done ? done : answer;
}

static vm_fault_t memory_fault(struct vm_fault *vmf)
{
	return LOOKED_AT(FAULT, brain->faults->fault(vmf));
}

static vm_fault_t memory_mkwrite(struct vm_fault *vmf)
{
	return LOOKED_AT(MKWRITE, brain->faults->page_mkwrite(vmf));
}

/* It maps nothing and is here only to be here, as in fault.c. */
static vm_fault_t memory_map_pages(struct vm_fault *vmf, pgoff_t start, pgoff_t end)
{
	return 0;
}

const struct vm_operations_struct virtax_memory_vm_operations = {
	.fault = memory_fault,
	.map_pages = memory_map_pages,
	.page_mkwrite = memory_mkwrite,
};
E(virtax_memory_vm_operations);

static const struct file_operations control_operations = { .owner = THIS_MODULE, .unlocked_ioctl = control_ioctl };
static const struct file_operations memory_operations = {
	.owner = THIS_MODULE, .open = memory_open, .release = memory_release, .unlocked_ioctl = memory_ioctl, .mmap = memory_mmap,
};
static const struct file_operations storage_operations = {
	.owner = THIS_MODULE, .open = storage_open, .release = storage_release, .unlocked_ioctl = storage_ioctl,
	.read = storage_read, .write = storage_write,
};
struct miscdevice virtax_control_device = { .minor = MISC_DYNAMIC_MINOR, .name = "virtax-control", .fops = &control_operations, .mode = 0600 };
struct miscdevice virtax_memory_device = { .minor = MISC_DYNAMIC_MINOR, .name = "virtax-memory", .fops = &memory_operations, .mode = 0600 };
struct miscdevice virtax_storage_device = { .minor = MISC_DYNAMIC_MINOR, .name = "virtax-storage", .fops = &storage_operations, .mode = 0600 };

static u64 brain_away_work(void)
{
	return IN_BRAIN(u64, AWAY_WORK, brain->away_work());
}

static void brain_away_flush(void)
{
	(void)IN_BRAIN(int, AWAY_FLUSH, (brain->away_flush(), 0));
}

static bool brain_away_listed(void)
{
	return IN_BRAIN(bool, AWAY_LISTED, brain->away_listed());
}

/* The switch. All of it is under `swapping`, which is never held while anything waits for a call to finish. */
static DEFINE_MUTEX(swapping);
static enum { IDLE, DRAINING, TRIAL, UNDOING } state;
static const char *const state_names[] = { "idle", "draining", "trial", "undoing" };
static const char *last = "none";	/* how the last swap ended */
static const char *ending;		/* how this one will */
static struct seat *other;		/* in play beside the current brain */
static unsigned long empty;		/* SRCU's word for: every call from before the pointer changed is over */
static unsigned long until;		/* when the limit or the trial is over, in jiffies */
static uint trial_wanted;
static ktime_t began;
static u64 swaps, undos, refused, drain_us;
static uint limit_ms = 10000;
module_param(limit_ms, uint, 0644);
MODULE_PARM_DESC(limit_ms, "how long a swap waits for calls inside the old brain before the old brain comes back");
static uint trial_ms;
module_param(trial_ms, uint, 0644);
MODULE_PARM_DESC(trial_ms, "how long a new brain is on trial: without confirm the old one comes back. 0: no trial");

static void swap_step(struct work_struct *work);
static DECLARE_DELAYED_WORK(stepping, swap_step);

static struct seat *current_seat(void)
{
	return rcu_dereference_protected(now, lockdep_is_held(&swapping));
}

static const char *name_of(const struct seat *seat)
{
	return seat->brain->owner ? module_name(seat->brain->owner) : "built-in";
}

/* Points new calls at `to` and tells the other brain to let its waiting calls go. */
static void make_current(struct seat *to)
{
	other = current_seat();
	smp_store_release(to->brain->leaving, false);
	rcu_assign_pointer(now, to);
	smp_store_release(other->brain->leaving, true);
	smp_mb__before_atomic();
	atomic64_inc(&virtax_away_generation);
	wake_up_all(&virtax_away_room_queue);
	empty = start_poll_synchronize_srcu(&inside);
}

static void turn_back(const char *why)
{
	ending = why;
	make_current(other);
	state = UNDOING;
	pr_info("virtax_host: back to brain %s: %s\n", name_of(current_seat()), why);
}

/* The swap is over. The other brain is empty and may be taken out. */
static void settle(void)
{
	if (state == UNDOING)
		undos++;
	else
		swaps++;
	last = ending;
	state = IDLE;
	WRITE_ONCE(tried, NULL);
	module_put(other->brain->owner);
	other = NULL;
}

/* A trial only waits for its end. Anything else is looked at once a tick. */
static void look_again(void)
{
	unsigned long wait = state == TRIAL && time_before(jiffies, until) ? until - jiffies : 1;

	mod_delayed_work(system_unbound_wq, &stepping, wait);
}

static void look_now(void)
{
	mod_delayed_work(system_unbound_wq, &stepping, 0);
}

static void swap_step(struct work_struct *work)
{
	mutex_lock(&swapping);
	if (READ_ONCE(caught) && (state == DRAINING || state == TRIAL)) {
		pr_err("virtax_host: brain %s gave %s\n", name_of(current_seat()), caught);
		turn_back("wrong");
	}
	switch (state) {
	case DRAINING:
		if (poll_state_synchronize_srcu(&inside, empty)) {
			drain_us = ktime_us_delta(ktime_get(), began);
			if (trial_wanted) {
				state = TRIAL;
				until = jiffies + msecs_to_jiffies(trial_wanted);
			} else {
				settle();
			}
		} else if (time_after_eq(jiffies, until)) {
			turn_back("limit");
		}
		break;
	case TRIAL:
		if (time_after_eq(jiffies, until))
			turn_back("expired");
		break;
	case UNDOING:
		if (poll_state_synchronize_srcu(&inside, empty))
			settle();
		break;
	case IDLE:
		break;
	}
	if (state != IDLE)
		look_again();
	mutex_unlock(&swapping);
}

static int swap_to(const char *name)
{
	struct seat *seat, *to = NULL;

	lockdep_assert_held(&swapping);
	if (state != IDLE)
		return -EBUSY;
	list_for_each_entry(seat, &seats, list)
		if (sysfs_streq(name, name_of(seat)))
			to = seat;
	if (!to)
		return -ENOENT;
	if (to == current_seat())
		return -EALREADY;
	if (!try_module_get(to->brain->owner))
		return -ENOENT;
	trial_wanted = READ_ONCE(trial_ms);
	WRITE_ONCE(caught, NULL);
	WRITE_ONCE(tried, trial_wanted ? to : NULL);
	until = jiffies + msecs_to_jiffies(READ_ONCE(limit_ms));
	began = ktime_get();
	ending = "done";
	make_current(to);
	state = DRAINING;
	look_again();
	pr_info("virtax_host: swap from brain %s to %s\n", name_of(other), name_of(to));
	return 0;
}

static bool fits(const struct virtax_brain *brain)
{
	const struct virtax_brain *own = &virtax_this_brain;
	u32 table, row;

	if (brain->size != own->size || brain->abi != own->abi || brain->rules != own->rules) {
		pr_err("virtax_host: refused a brain made for another shell\n");
		return false;
	}
	for (table = 0; table < ARRAY_SIZE(own->layouts); table++) {
		const struct virtax_layout_table *theirs = brain->layouts[table], *ours = own->layouts[table];

		for (row = 0; row < max(theirs->count, ours->count); row++) {
			if (row < theirs->count && row < ours->count && !memcmp(&theirs->rows[row], &ours->rows[row], sizeof(*ours->rows)))
				continue;
			pr_err("virtax_host: refused brain %s, its records differ at: %s\n", module_name(brain->owner),
			       row < theirs->count ? theirs->rows[row].what : ours->rows[row].what);
			return false;
		}
	}
	return true;
}

/* A loaded brain says that it is there. It does nothing until it is ordered. */
int virtax_brain_offer(const struct virtax_brain *brain)
{
	struct seat *seat;

	if (!fits(brain)) {
		mutex_lock(&swapping);
		refused++;
		mutex_unlock(&swapping);
		return -EINVAL;
	}
	seat = kzalloc(sizeof(*seat), GFP_KERNEL);
	if (!seat)
		return -ENOMEM;
	seat->brain = brain;
	seat->calls = __alloc_percpu(sizeof(u64) * WAYS, sizeof(u64));
	if (!seat->calls) {
		kfree(seat);
		return -ENOMEM;
	}
	mutex_lock(&swapping);
	list_add_tail(&seat->list, &seats);
	mutex_unlock(&swapping);
	return 0;
}
E(virtax_brain_offer);

void virtax_brain_withdraw(const struct virtax_brain *brain)
{
	struct seat *seat, *next;

	mutex_lock(&swapping);
	list_for_each_entry_safe(seat, next, &seats, list) {
		if (seat->brain != brain)
			continue;
		list_del(&seat->list);
		free_percpu(seat->calls);
		kfree(seat);
	}
	mutex_unlock(&swapping);
}
E(virtax_brain_withdraw);

/*
 * The shell itself goes. Loaded brains hold it, so only the one built in is
 * left and no swap is under way. A fault that gave its lock back may still be
 * on its way out of the brain: it is waited for before the records go.
 */
void virtax_switch_exit(void)
{
	WARN_ON(state != IDLE);
	cancel_delayed_work_sync(&stepping);
	synchronize_srcu(&inside);
}

/* What root reads and writes in /sys/module/virtax_host/parameters. */
static int brain_set(const char *value, const struct kernel_param *param)
{
	int error;

	mutex_lock(&swapping);
	error = swap_to(value);
	mutex_unlock(&swapping);
	return error;
}

static int brain_get(char *buffer, const struct kernel_param *param)
{
	int length;

	mutex_lock(&swapping);
	length = sysfs_emit(buffer, "%s\n", name_of(current_seat()));
	mutex_unlock(&swapping);
	return length;
}
static const struct kernel_param_ops brain_ops = { .set = brain_set, .get = brain_get };
module_param_cb(brain, &brain_ops, NULL, 0644);
MODULE_PARM_DESC(brain, "the current brain. Write the name of a loaded one, or built-in, to swap to it");

static int confirm_set(const char *value, const struct kernel_param *param)
{
	int error = -EINVAL;

	mutex_lock(&swapping);
	if (state == TRIAL && sysfs_streq(value, "1")) {
		error = READ_ONCE(caught) ? -EIO : 0;
		if (!error)
			settle();
	}
	mutex_unlock(&swapping);
	return error;
}
static const struct kernel_param_ops confirm_ops = { .set = confirm_set };
module_param_cb(confirm, &confirm_ops, NULL, 0200);
MODULE_PARM_DESC(confirm, "write 1 to keep the brain that is on trial");

static int undo_set(const char *value, const struct kernel_param *param)
{
	int error = -EINVAL;

	mutex_lock(&swapping);
	if ((state == TRIAL || state == DRAINING) && sysfs_streq(value, "1")) {
		turn_back("undone");
		look_again();
		error = 0;
	}
	mutex_unlock(&swapping);
	return error;
}
static const struct kernel_param_ops undo_ops = { .set = undo_set };
module_param_cb(undo, &undo_ops, NULL, 0200);
MODULE_PARM_DESC(undo, "write 1 during a swap or a trial to bring the old brain back");

static int text_get(char *buffer, const struct kernel_param *param)
{
	int length;

	mutex_lock(&swapping);
	length = sysfs_emit(buffer, "%s\n", param->arg ? *(const char **)param->arg : state_names[state]);
	mutex_unlock(&swapping);
	return length;
}
static const struct kernel_param_ops text_ops = { .get = text_get };
module_param_cb(state, &text_ops, NULL, 0444);
MODULE_PARM_DESC(state, "idle, draining, trial or undoing");
module_param_cb(last, &text_ops, &last, 0444);
MODULE_PARM_DESC(last, "how the last swap ended: none, done, limit, undone, expired or wrong");
module_param_cb(wrong, &text_ops, &wrong, 0444);
MODULE_PARM_DESC(wrong, "the last wrong thing a brain did that the gate saw");

static int count_get(char *buffer, const struct kernel_param *param)
{
	int length;

	mutex_lock(&swapping);
	length = sysfs_emit(buffer, "%llu\n", *(u64 *)param->arg);
	mutex_unlock(&swapping);
	return length;
}
static const struct kernel_param_ops count_ops = { .get = count_get };
module_param_cb(swaps, &count_ops, &swaps, 0444);
MODULE_PARM_DESC(swaps, "how many swaps ended with the new brain in place");
module_param_cb(undos, &count_ops, &undos, 0444);
MODULE_PARM_DESC(undos, "how many ended with the old brain back");
module_param_cb(refused, &count_ops, &refused, 0444);
MODULE_PARM_DESC(refused, "how many brains did not fit");
module_param_cb(drain_us, &count_ops, &drain_us, 0444);
MODULE_PARM_DESC(drain_us, "at most how long the last swap waited for the calls in the old brain. It is looked at once a tick");

static int pages_get(char *buffer, const struct kernel_param *param)
{
	return sysfs_emit(buffer, "%lld\n", atomic64_read((atomic64_t *)param->arg));
}
static const struct kernel_param_ops pages_ops = { .get = pages_get };
module_param_cb(pages_checked, &pages_ops, &pages_checked, 0444);
MODULE_PARM_DESC(pages_checked, "how many pages the gate looked at");
module_param_cb(pages_unsure, &pages_ops, &pages_unsure, 0444);
MODULE_PARM_DESC(pages_unsure, "for how many of them it could not tell");
module_param_cb(pages_wrong, &pages_ops, &pages_wrong, 0444);
MODULE_PARM_DESC(pages_wrong, "how many were wrong, with error answers");

/* One line for each brain: its name, then WAY=COUNT for every way in. */
static int calls_get(char *buffer, const struct kernel_param *param)
{
	const struct seat *seat;
	int length = 0, way, cpu;

	mutex_lock(&swapping);
	list_for_each_entry(seat, &seats, list) {
		length += sysfs_emit_at(buffer, length, "%s", name_of(seat));
		for (way = 0; way < WAYS; way++) {
			u64 sum = 0;

			for_each_possible_cpu(cpu)
				sum += per_cpu_ptr(seat->calls, cpu)[way];
			if (way >= CONTROL && way <= CONTROL_LAST)
				length += sysfs_emit_at(buffer, length, " control_%d=%llu", way - CONTROL + 1, sum);
			else
				length += sysfs_emit_at(buffer, length, " %s=%llu", way_names[way], sum);
		}
		length += sysfs_emit_at(buffer, length, "\n");
	}
	mutex_unlock(&swapping);
	return length;
}
static const struct kernel_param_ops calls_ops = { .get = calls_get };
module_param_cb(calls, &calls_ops, NULL, 0444);
MODULE_PARM_DESC(calls, "how often each brain was called, by way in");

static struct task_struct *virtax_away_thread;

/* From here on it is virtax's own thread, which split.py takes out of away.c. Its three calls go to the current brain. */
