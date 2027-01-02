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
#include <linux/delay.h>
#include <linux/file.h>
#include <linux/hash.h>
#include <linux/highmem.h>
#include <linux/jiffies.h>
#include <linux/kthread.h>
#include <linux/ktime.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/percpu.h>
#include <linux/rwsem.h>
#include <linux/pid.h>
#include <linux/sched/mm.h>
#include <linux/sched/signal.h>
#include <linux/sched/task.h>
#include <linux/slab.h>
#include <linux/srcu.h>
#include <linux/sysfs.h>
#include <linux/uaccess.h>
#include <linux/workqueue.h>
#include <linux/xarray.h>

#include "virtax.h"
#include "abi.h"
#include "repair.h"

/* The lasting state of the brains' C files, and what they need of lock.c, heap.c and parallel.c. */
#define E(name) EXPORT_SYMBOL_GPL(name)
#ifdef VIRTAX_ATTACH
struct mutex *virtax_at_taking; E(virtax_at_taking);
atomic64_t *virtax_at_held; E(virtax_at_held);
atomic64_t *virtax_at_writing; E(virtax_at_writing);
struct page * *virtax_at_zero; E(virtax_at_zero);
struct vfsmount * *virtax_at_mount; E(virtax_at_mount);
wait_queue_head_t *virtax_at_away_work_queue; E(virtax_at_away_work_queue);
wait_queue_head_t *virtax_at_away_room_queue; E(virtax_at_away_room_queue);
atomic64_t *virtax_at_away_generation; E(virtax_at_away_generation);
atomic_t *virtax_at_away_kicked; E(virtax_at_away_kicked);
atomic_t *virtax_at_away_flushing; E(virtax_at_away_flushing);
atomic_t *virtax_at_away_writers; E(virtax_at_away_writers);
atomic_t *virtax_at_away_full; E(virtax_at_away_full);
spinlock_t *virtax_at_kept_lock; E(virtax_at_kept_lock);
struct virtax_kept_slot *virtax_at_kept; E(virtax_at_kept);
const struct vm_operations_struct *virtax_at_faults; E(virtax_at_faults);
static const struct file_operations *stock_memory_operations;
#else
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
#endif
E(virtax_lock); E(virtax_unlock); E(virtax_buckets_new); E(virtax_buckets_free); E(virtax_bucket_lock);
E(virtax_bucket_unlock); E(virtax_full_barrier); E(virtax_nap); E(virtax_alloc); E(virtax_free);
E(virtax_copy_to_user); E(virtax_refuse_runs_buffer); E(virtax_random); E(virtax_parallel);
E(virtax_repair_listed); E(virtax_repair_gone); E(virtax_repair_gathered);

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
#ifdef VIRTAX_ATTACH
static struct seat stock_seat;
#endif
static struct seat built_in = {
#ifdef VIRTAX_ATTACH
	.list = { &seats, &stock_seat.list },
#else
	.list = { &seats, &seats },
#endif
	.brain = &virtax_this_brain, .calls = built_in_calls };
#ifdef VIRTAX_ATTACH
/* The code of the module that runs: where everything is before, and goes back to. It never leaves, and it makes no calls to the repair. */
#include "ways.h"
static DEFINE_PER_CPU(u64 [WAYS], stock_calls);
static struct seat stock_seat = { .list = { &built_in.list, &seats }, .brain = &stock_brain, .calls = stock_calls };
static struct list_head seats = { &stock_seat.list, &built_in.list };
static struct seat __rcu *now = RCU_INITIALIZER(&stock_seat);
static bool armed;		/* the repair works: every brain in play calls it */
bool virtax_minds; E(virtax_minds);	/* a failed page is given to nobody. Before that it is treated as stock does */
#else
static const bool left;
static struct list_head seats = { &built_in.list, &built_in.list };
static struct seat __rcu *now = RCU_INITIALIZER(&built_in);
#endif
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
const char *virtax_gate_judge(void *memory, u64 offset, struct page *page, bool write, void *table, u32 bucket, int own, void *before);
int virtax_gate_before(void *memory, u64 offset, void *table, u32 bucket, void **before);
const char *virtax_gate_after(void *memory, u64 offset, int own, void *before, struct page *passed);
void virtax_gate_undo(void *memory, u64 offset, int own, void *before);
bool virtax_gate_nowhere(void *memory, u64 offset);
bool virtax_gate_lost(void *memory, u64 offset, int own, void *before);
bool virtax_gate_blind(struct page *page);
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

/* A page may be broken and nobody knows it yet. An ordinary read would stop the server, where this one gives false. */
static bool read_part(void *into, struct page *page, size_t at, size_t size)
{
	void *address = kmap_local_page(page);
	unsigned long left = copy_mc_to_kernel(into, address + at, size);

	kunmap_local(address);
	return !left;
}

static bool readable(struct page *page)
{
	u8 part[256];
	size_t at;

	for (at = 0; at < PAGE_SIZE; at += sizeof(part))
		if (!read_part(part, page, at, sizeof(part)))
			return false;
	return true;
}

/* Marked as failed, or broken and not marked yet: who copies such a page marks the copy, and Linux comes to the page a little later. */
bool virtax_gate_failed(struct page *page);
bool virtax_gate_failed(struct page *page)
{
	return PageHWPoison(page) ? virtax_page_failed(page) : !readable(page);
}

bool virtax_gate_same(struct page *page, struct page *other)
{
	u8 one[256], two[256];
	size_t at;

	/* A failed page is never read. A copy of one is marked too, and is right only for one. */
	if (PageHWPoison(page) || PageHWPoison(other)) {
		if (!virtax_page_failed(page) && !virtax_page_failed(other))
			return true;
		return PageHWPoison(page) && (PageHWPoison(other) || !readable(other));
	}
	for (at = 0; at < PAGE_SIZE; at += sizeof(one))
		if (!read_part(one, page, at, sizeof(one)) || !read_part(two, other, at, sizeof(two)) || memcmp(one, two, sizeof(one)))
			return false;
	return true;
}

/* A failed page before the repair is on: machines still get it, as from stock, and nobody reads it here. */
bool virtax_gate_blind(struct page *page)
{
	return PageHWPoison(page) && !virtax_page_failed(page);
}

/*
 * A fault that is looked at. The locks are the shell's, so it sees when the
 * fault locks its page, and looks at what is there before the brain acts.
 * It is not on the stack and it holds its task: when new code crashes in the
 * middle of a fault, both are gone and this must stay.
 */
struct look {
	struct hlist_node node;
	struct task_struct *task;
	const struct seat *seat;		/* the brain that answers */
	void *memory;				/* NULL once the fault's lock is dropped: the memory may be gone */
	void *table;				/* table and bucket: the lock it holds, or NULL */
	void *before;				/* the chain of layers when that lock was taken */
	struct page *passed;			/* the page that was found right */
	u64 offset;
	u64 began;
	u32 bucket;
	int own;
	int reading;				/* of `inside` */
	bool lost;				/* the page that the machine must see has failed: an error is right */
};
#define LOOKS 256
#define CRASHED_NS (NSEC_PER_SEC / 2)	/* so that a fault which a program causes while it ends is not taken for a crash */
static struct { spinlock_t lock; struct hlist_head list; } looks[LOOKS] = { [0 ... LOOKS - 1] = { .lock = __SPIN_LOCK_UNLOCKED(looks.lock) } };
static atomic_t looking;
static atomic64_t faults_timed, faults_ns;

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

static bool on_trial(const struct seat *seat)
{
	return seat == READ_ONCE(tried) && READ_ONCE(check_trial);
}

static struct look *look_begin(struct vm_fault *vmf, const struct seat *seat, void *memory, int reading)
{
	u32 at = hash_ptr(current, ilog2(LOOKS));
	struct look *look;

	if (likely(!READ_ONCE(check_always) && !on_trial(seat)) || look_of(current))
		return NULL;
	look = kmalloc(sizeof(*look), GFP_KERNEL | __GFP_NOFAIL);
	*look = (struct look){ .task = get_task_struct(current), .seat = seat, .memory = memory, .offset = vmf->pgoff, .own = -1,
			       .began = ktime_get_ns(), .reading = reading };
	spin_lock(&looks[at].lock);
	hlist_add_head(&look->node, &looks[at].list);
	spin_unlock(&looks[at].lock);
	atomic_inc(&looking);
	return look;
}

static void look_end(struct look *look)
{
	u32 at = hash_ptr(current, ilog2(LOOKS));

	atomic_dec(&looking);
	spin_lock(&looks[at].lock);
	hlist_del(&look->node);
	spin_unlock(&looks[at].lock);
	atomic64_inc(&faults_timed);
	atomic64_add(ktime_get_ns() - look->began, &faults_ns);
	put_task_struct(look->task);
	kfree(look);
}

/* Whether a fault has been in this brain for longer than that. It hangs there, or it has crashed. */
static bool stuck_in(const struct seat *seat, u64 ns)
{
	u64 before = ktime_get_ns() - ns;
	struct look *look;
	bool stuck = false;
	u32 at;

	for (at = 0; at < LOOKS && !stuck; at++) {
		spin_lock(&looks[at].lock);
		hlist_for_each_entry(look, &looks[at].list, node)
			if (look->seat == seat && (s64)(look->began - before) < 0)
				stuck = true;
		spin_unlock(&looks[at].lock);
	}
	return stuck;
}

/* Whether the fault must end here, because the brain on trial did something wrong. */
static bool stopped(const struct seat *seat, const char *why)
{
	atomic64_inc(&pages_wrong);
	WRITE_ONCE(wrong, why);
	if (!on_trial(seat))
		return false;
	if (!cmpxchg(&caught, NULL, why))
		look_now();
	return true;
}

/* lock.c calls these with the bucket locked. */
void virtax_gate_locked(struct mutex *table, u32 bucket)
{
	struct look *look = look_of(current);
	void *before;
	int own = look && look->memory ? virtax_gate_before(look->memory, look->offset, table, bucket, &before) : -1;

	if (own < 0)
		return;
	look->table = table;
	look->bucket = bucket;
	look->own = own;
	look->before = before;
	look->passed = NULL;
}

static void look_last(struct look *look)
{
	const char *why;

	why = look->memory ? virtax_gate_after(look->memory, look->offset, look->own, look->before, look->passed) : NULL;
	if (why && stopped(look->seat, why))
		virtax_gate_undo(look->memory, look->offset, look->own, look->before);
	look->table = NULL;
	look->before = NULL;
}

void virtax_gate_unlocking(struct mutex *table, u32 bucket)
{
	struct look *look = look_of(current);

	if (look && look->table == table && look->bucket == bucket)
		look_last(look);
}

/*
 * New code may crash in the middle of a fault. Linux ends the task there and
 * then, so it never comes back from the brain. This gives back what it holds
 * here: the page as it was, the lock of its bucket, and its place in the
 * brain, which can then be taken out. Nothing is done about the module's one
 * big lock: what it guards may be half changed, and standing still is better
 * than wrong bytes. Says whether the brain on trial crashed.
 */
static bool bury(void)
{
	struct look *look, *dead;
	bool crashed = false;
	u32 at;

	if (IS_ENABLED(CONFIG_PREEMPT_RT) || !test_taint(TAINT_DIE))	/* with RT only its owner can unlock a mutex */
		return false;
	for (at = 0; at < LOOKS; at++) {
		do {
			dead = NULL;
			spin_lock(&looks[at].lock);
			hlist_for_each_entry(look, &looks[at].list, node)
				if (READ_ONCE(look->task->flags) & PF_EXITING && ktime_get_ns() - look->began > CRASHED_NS)
					dead = look;
			if (dead)
				hlist_del(&dead->node);
			spin_unlock(&looks[at].lock);
			if (!dead)
				break;
			atomic_dec(&looking);
			pr_err("virtax_host: brain %s crashed in a fault\n", dead->seat->brain->owner ? module_name(dead->seat->brain->owner) : "built-in");
			crashed |= dead->seat == READ_ONCE(tried);
			if (dead->table) {
				struct mutex *lock = (struct mutex *)dead->table + dead->bucket;

				look_last(dead);
				mutex_unlock(lock);
			}
			__srcu_read_unlock(&inside, dead->reading);
			put_task_struct(dead->task);
			kfree(dead);
		} while (true);
	}
	return crashed;
}

/* A brain is about to drop the lock that keeps the fault's memory there. */
void virtax_gate_released(void)
{
	struct look *look = look_of(current);

	if (look)
		look->memory = NULL;
}
E(virtax_gate_released);

static bool may_map(struct vm_fault *vmf, u64 offset, struct page *page, bool write)
{
	struct look *look = look_of(current);
	const char *why;
	bool its;

	if (likely(!look))
		return true;
	its = offset == look->offset;		/* else a neighbour */
	why = look->memory ? virtax_gate_judge(look->memory, offset, page, write, look->table, look->bucket, its ? look->own : -1, look->before) :
			     "a page after it gave the fault's lock back";
	atomic64_inc(&pages_checked);
	if (why == virtax_gate_unsure || (!why && PageHWPoison(page)))		/* a failed page is not read */
		atomic64_inc(&pages_unsure);
	else if (why && stopped(look->seat, why)) {
		if (its && look->memory && look->table)
			virtax_gate_undo(look->memory, offset, look->own, look->before);
		return false;
	}
	if (its)
		look->passed = page;
	return true;
}

/* A lost page is mapped for nobody. That is no fault of the brain, when the machine really has a lost page there. */
static vm_fault_t lost(u64 offset)
{
	struct look *look = look_of(current);

	if (!look)
		return VM_FAULT_HWPOISON;
	if (look->memory && virtax_gate_lost(look->memory, offset, look->own, look->before)) {
		look->lost = true;
		return VM_FAULT_HWPOISON;
	}
	return stopped(look->seat, "a failed page where the machine has a sound one") ? VM_FAULT_NOPAGE : VM_FAULT_HWPOISON;
}

vm_fault_t virtax_insert(struct vm_fault *vmf, struct page *page, bool write)
{
	if (unlikely(virtax_page_failed(page)))
		return lost(vmf->pgoff);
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
	return !virtax_page_failed(page) && may_map(vmf, vmf->pgoff + offset, page, false) &&
	       vm_insert_page(vmf->vma, vmf->address + offset * (long)PAGE_SIZE, page) == 0;
}
E(virtax_insert_near);

/*
 * One machine first. Until the new brain is let to all, only the faults of
 * the chosen memory go to it. Before that memory can go, the monitor's file is
 * closed: then it is not chosen any more, and no other can be taken for it.
 */
static void *first_memory;
static const struct seat *first_seat;
static const struct file *first_file;	/* only compared */

static vm_fault_t fault_in(struct vm_fault *vmf, enum way way)
{
	void *memory = virtax_taken_memory(vmf->vma->vm_file);
	int reading = srcu_read_lock(&inside);
	void *chosen = smp_load_acquire(&first_memory);
	const struct seat *seat = unlikely(chosen) && chosen == memory ? READ_ONCE(first_seat) : srcu_dereference(now, &inside);
	const struct vm_operations_struct *faults = seat->brain->faults;
	struct look *look = left ? NULL : look_begin(vmf, seat, memory, reading);
	vm_fault_t answer;

	this_cpu_inc(seat->calls[way]);
	answer = way == FAULT ? faults->fault(vmf) : faults->page_mkwrite(vmf);
	/* A machine does not survive an error for an answer. A brain on trial gets no second try, the machine does. */
	if (unlikely(answer & VM_FAULT_ERROR) && look && on_trial(seat) && !(answer & VM_FAULT_HWPOISON && look->lost) &&
	    !(answer & VM_FAULT_SIGBUS && look->memory && virtax_gate_nowhere(memory, look->offset)) &&
	    stopped(seat, "an error for an answer to the machine"))
		answer = VM_FAULT_NOPAGE;
	if (look)
		look_end(look);
	srcu_read_unlock(&inside, reading);
	return answer;
}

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
	if (READ_ONCE(first_file) == file && xchg(&first_memory, NULL))
		look_now();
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
	return fault_in(vmf, FAULT);
}

static vm_fault_t memory_mkwrite(struct vm_fault *vmf)
{
	return fault_in(vmf, MKWRITE);
}

/* It maps nothing and is here only to be here, as in fault.c. */
static vm_fault_t memory_map_pages(struct vm_fault *vmf, pgoff_t start, pgoff_t end)
{
	return 0;
}

#ifndef VIRTAX_ATTACH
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

#endif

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
static enum { IDLE, FIRST, DRAINING, TRIAL, UNDOING } state;
static const char *const state_names[] = { "idle", "first", "draining", "trial", "undoing" };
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

static uint first;
module_param(first, uint, 0644);
MODULE_PARM_DESC(first, "the process of a machine's monitor: the next brain gets only that machine's faults, until all is written 1. 0: all at once");

static void swap_step(struct work_struct *work);
static DECLARE_DELAYED_WORK(stepping, swap_step);

static struct seat *current_seat(void)
{
	return rcu_dereference_protected(now, lockdep_is_held(&swapping));
}

static const char *name_of(const struct seat *seat)
{
#ifdef VIRTAX_ATTACH
	if (seat == &stock_seat)
		return "stock";
#endif
	return seat->brain->owner ? module_name(seat->brain->owner) : "built-in";
}

/* No new call goes to the other brain from here on. Those that wait in it are told to go. */
static void let_out(void)
{
	smp_store_release(&first_memory, NULL);
	smp_store_release(other->brain->leaving, true);
	smp_mb__before_atomic();
	atomic64_inc(&virtax_away_generation);
	wake_up_all(&virtax_away_room_queue);
	empty = start_poll_synchronize_srcu(&inside);
}

/* Points new calls at `to`. */
static void make_current(struct seat *to)
{
	other = current_seat();
	smp_store_release(to->brain->leaving, false);
	rcu_assign_pointer(now, to);
	let_out();
}

static void turn_back(const char *why)
{
	ending = why;
	if (state == FIRST)
		let_out();		/* for all others the old brain never went */
	else
		make_current(other);
	state = UNDOING;
	pr_info("virtax_host: back to brain %s: %s\n", name_of(current_seat()), why);
}

/* All machines go to the brain that the first one is on. */
static void widen(void)
{
	struct seat *to = other;

	until = jiffies + msecs_to_jiffies(READ_ONCE(limit_ms));
	began = ktime_get();
	make_current(to);
	state = DRAINING;
	pr_info("virtax_host: all machines go to brain %s\n", name_of(to));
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
	WRITE_ONCE(first_file, NULL);
}

/* On trial there is a look each second whether a fault is stuck. Anything else is looked at once a tick. */
static void look_again(void)
{
	unsigned long wait = (state == TRIAL || state == FIRST) && time_before(jiffies, until) ? min(until - jiffies, (unsigned long)HZ) : 1;

	mod_delayed_work(system_unbound_wq, &stepping, wait);
}

static void look_now(void)
{
	mod_delayed_work(system_unbound_wq, &stepping, 0);
}

static void swap_step(struct work_struct *work)
{
	bool crashed = bury();

	mutex_lock(&swapping);
	if (crashed && (state == FIRST || state == DRAINING || state == TRIAL))
		turn_back("crashed");
	if (READ_ONCE(caught) && (state == FIRST || state == DRAINING || state == TRIAL)) {
		pr_err("virtax_host: brain %s gave %s\n", name_of(state == FIRST ? other : current_seat()), caught);
		turn_back("wrong");
	}
	if (state == FIRST && !READ_ONCE(first_memory))
		turn_back("gone");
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
	case FIRST:
	case TRIAL:
		if (time_after_eq(jiffies, until))
			turn_back("expired");
		else if (stuck_in(READ_ONCE(tried), (u64)READ_ONCE(limit_ms) * NSEC_PER_MSEC))
			turn_back("stuck");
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

#ifdef VIRTAX_ATTACH
#define MEMORY_OPERATIONS stock_memory_operations
#else
#define MEMORY_OPERATIONS (&memory_operations)
#endif
/*
 * The one memory that a process, a machine's monitor, has mapped. It gives
 * back a file that keeps it, and says where the mapped part ends. NULL: it
 * has none, or more than one.
 */
static struct file *memory_of(int process, u64 *end)
{
	struct task_struct *task = NULL;
	struct file *found = NULL;
	bool more = false;
	struct vm_area_struct *vma;
	struct mm_struct *mm;
	struct pid *pid;
	int tries;

	pid = find_get_pid(process);
	if (pid)
		task = get_pid_task(pid, PIDTYPE_TGID);
	put_pid(pid);
	mm = task ? get_task_mm(task) : NULL;
	if (task)
		put_task_struct(task);
	if (!mm)
		return NULL;
	*end = 0;
	for (tries = 0; !mmap_read_trylock(mm); tries++) {	/* when new code hangs or has crashed in it, its lock may never come back */
		if (tries == 1000) {
			mmput_async(mm);
			return NULL;
		}
		usleep_range(500, 1000);
	}
	{
		VMA_ITERATOR(at, mm, 0);

		for_each_vma(at, vma) {
			if (!vma->vm_file || vma->vm_file->f_op != MEMORY_OPERATIONS || !virtax_taken_memory(vma->vm_file))
				continue;
			if (!found)
				found = get_file(vma->vm_file);
			else if (virtax_taken_memory(vma->vm_file) != virtax_taken_memory(found))
				more = true;
			*end = max_t(u64, *end, vma->vm_pgoff + vma_pages(vma));
		}
	}
	mmap_read_unlock(mm);
	mmput(mm);
	if (found && more) {
		fput(found);
		return NULL;
	}
	return found;
}

#ifdef VIRTAX_ATTACH
static bool virtax_may_swap(void);
#endif
static int swap_to(const char *name)
{
	struct seat *seat, *to = NULL;
	struct file *file = NULL;
	u64 end;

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
#ifdef VIRTAX_ATTACH
	if (left)
		return -ENODEV;
	if (!virtax_may_swap())		/* some calls still go past the shell */
		return -EAGAIN;
	if (to == &stock_seat && armed)	/* stock would not tell the repair what leaves */
		return -EPERM;
#endif
	trial_wanted = READ_ONCE(trial_ms);
	if (first && !trial_wanted)
		return -EINVAL;
	if (!try_module_get(to->brain->owner))
		return -ENOENT;
	if (first) {
		file = memory_of(first, &end);
		if (!file) {
			module_put(to->brain->owner);
			return -ESRCH;
		}
	}
	WRITE_ONCE(caught, NULL);
	WRITE_ONCE(tried, trial_wanted ? to : NULL);
	ending = "done";
	if (file) {
		other = to;
		smp_store_release(to->brain->leaving, false);
		WRITE_ONCE(first_seat, to);
		WRITE_ONCE(first_file, file);
		smp_store_release(&first_memory, virtax_taken_memory(file));
		fput(file);
		until = jiffies + msecs_to_jiffies(trial_wanted);
		state = FIRST;
		look_again();
		pr_info("virtax_host: brain %s gets the memory of process %u first\n", name_of(to), first);
		return 0;
	}
	until = jiffies + msecs_to_jiffies(READ_ONCE(limit_ms));
	began = ktime_get();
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

/* A brain is not kept while a fault has been in it for so long: it may hang there. */
#define KEEP_NS NSEC_PER_SEC
static int confirm_set(const char *value, const struct kernel_param *param)
{
	int error = -EINVAL;

	mutex_lock(&swapping);
	if (state == TRIAL && sysfs_streq(value, "1")) {
		error = READ_ONCE(caught) ? -EIO : stuck_in(READ_ONCE(tried), KEEP_NS) ? -EAGAIN : 0;
		if (!error)
			settle();
	}
	mutex_unlock(&swapping);
	return error;
}
static int all_set(const char *value, const struct kernel_param *param)
{
	int error = -EINVAL;

	mutex_lock(&swapping);
	if (state == FIRST && sysfs_streq(value, "1")) {
		error = READ_ONCE(caught) ? -EIO : READ_ONCE(first_memory) ? 0 : -ESRCH;
		if (!error) {
			widen();
			look_again();
		}
	}
	mutex_unlock(&swapping);
	return error;
}
static const struct kernel_param_ops all_ops = { .set = all_set };
module_param_cb(all, &all_ops, NULL, 0200);
MODULE_PARM_DESC(all, "write 1 to give all machines to the brain that the first one is on");

static const struct kernel_param_ops confirm_ops = { .set = confirm_set };
module_param_cb(confirm, &confirm_ops, NULL, 0200);
MODULE_PARM_DESC(confirm, "write 1 to keep the brain that is on trial. Try again: a fault has been in it for more than a second");

/*
 * A machine that runs for long asks for few pages, and then a trial shows
 * little. This takes a piece of its memory out of sight, as virtax does when
 * it must. The machine loses nothing: each page that it uses comes back with
 * a fault, through the brain on trial and the gate.
 */
#define SHOWN_AT_ONCE 16384
static int show_set(const char *value, const struct kernel_param *param)
{
	struct file *file;
	int process;
	u64 piece, end;
	bool trying;

	if (sscanf(value, "%d %llu", &process, &piece) != 2 || piece > U32_MAX)
		return -EINVAL;
	mutex_lock(&swapping);
	trying = state == FIRST || state == TRIAL;
	mutex_unlock(&swapping);
	if (!trying)
		return -EINVAL;
	file = memory_of(process, &end);
	if (!file)
		return -ESRCH;
	if (piece * SHOWN_AT_ONCE < end)
		unmap_mapping_range(file->f_mapping, (loff_t)piece * SHOWN_AT_ONCE << PAGE_SHIFT, (loff_t)SHOWN_AT_ONCE << PAGE_SHIFT, 1);
	fput(file);
	return piece * SHOWN_AT_ONCE < end ? 0 : -ERANGE;
}
static const struct kernel_param_ops show_ops = { .set = show_set };
module_param_cb(show, &show_ops, NULL, 0200);
MODULE_PARM_DESC(show, "on trial, write a monitor's process and a piece's number from 0: the machine asks for each page of these 64 MiB again");

static int undo_set(const char *value, const struct kernel_param *param)
{
	int error = -EINVAL;

	mutex_lock(&swapping);
	if ((state == FIRST || state == TRIAL || state == DRAINING) && sysfs_streq(value, "1")) {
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
MODULE_PARM_DESC(state, "idle, first, draining, trial or undoing");
module_param_cb(last, &text_ops, &last, 0444);
MODULE_PARM_DESC(last, "how the last swap ended: none, done, limit, undone, expired, wrong, stuck, crashed, or gone with the first machine");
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
module_param_cb(faults_timed, &pages_ops, &faults_timed, 0444);
MODULE_PARM_DESC(faults_timed, "how many faults the gate saw from begin to end");
module_param_cb(faults_ns, &pages_ops, &faults_ns, 0444);
MODULE_PARM_DESC(faults_ns, "and how long they took in all");
module_param_cb(pages_unsure, &pages_ops, &pages_unsure, 0444);
MODULE_PARM_DESC(pages_unsure, "for how many of them it could not tell: failed pages while the repair is off");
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

#ifdef VIRTAX_ATTACH
#include "attach.h"
#else
static struct task_struct *virtax_away_thread;
#endif

/* From here on it is virtax's own thread, which split.py takes out of away.c. Its three calls go to the current brain. */
