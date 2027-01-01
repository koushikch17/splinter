#ifndef VIRTAX_SHELL_H
#define VIRTAX_SHELL_H
/* What the shell and every brain share. It is included at the end of virtax.h. */
#include <linux/atomic.h>
#include <linux/mutex.h>
#include <linux/rwsem.h>
#include <linux/spinlock.h>
#include <linux/wait.h>
#include <linux/xarray.h>

#include "layout.h"

#define VIRTAX_UNREAD 1		/* in page->private: a copy of a page that could not be read, which holds nothing. add.py sets it */
#ifdef VIRTAX_ATTACH
extern bool virtax_minds;
#define virtax_page_failed(page) (PageHWPoison(page) && (READ_ONCE(virtax_minds) || page_private(page) == VIRTAX_UNREAD))
#else
#define virtax_page_failed(page) PageHWPoison(page)
#endif

/* What a brain offers. size comes first, so that the shell never reads past the end of an older one. */
struct virtax_brain {
	u32 size;
	u32 abi;
	u32 rules;
	struct module *owner;			/* NULL for the brain built into the shell */
	bool *leaving;				/* the shell says with it: finish, and do not wait for room */
	const struct file_operations *control;
	const struct file_operations *memory;
	const struct file_operations *storage;
	const struct vm_operations_struct *faults;
	u64 (*away_work)(void);
	void (*away_flush)(void);
	bool (*away_listed)(void);
	const struct virtax_layout_table *layouts[4];
};

/* In the shell. */
int virtax_brain_offer(const struct virtax_brain *brain);
void virtax_brain_withdraw(const struct virtax_brain *brain);
void virtax_switch_exit(void);
void virtax_store_locks(struct xarray *pages, spinlock_t *emptying);
void virtax_handle_lock(struct rw_semaphore *finishing);
void virtax_gate_locked(struct mutex *table, u32 bucket);
void virtax_gate_unlocking(struct mutex *table, u32 bucket);
void virtax_gate_released(void);

/* In each brain. */
extern const struct virtax_brain virtax_this_brain;
extern const struct file_operations virtax_brain_control, virtax_brain_memory, virtax_brain_storage;
extern const struct vm_operations_struct virtax_brain_faults;
extern const struct virtax_layout_table virtax_layout_zig, virtax_layout_store, virtax_layout_taken, virtax_layout_handle;
bool virtax_brain_leaving(void);
int virtax_brain_wait(u64 seen);

/* The lasting state of the C files: once, in the shell. */
#define VIRTAX_KEPT 4096
struct virtax_kept_slot {
	u64 slot;
	struct page *page;
};
#ifdef VIRTAX_ATTACH
/* Attached: it is the running module's own, found by name. */
extern struct mutex *virtax_at_taking;
#define virtax_taking (*virtax_at_taking)
extern atomic64_t *virtax_at_held;
#define virtax_held (*virtax_at_held)
extern atomic64_t *virtax_at_writing;
#define virtax_writing (*virtax_at_writing)
extern struct page * *virtax_at_zero;
#define virtax_zero (*virtax_at_zero)
extern struct vfsmount * *virtax_at_mount;
#define virtax_mount (*virtax_at_mount)
extern wait_queue_head_t *virtax_at_away_work_queue;
#define virtax_away_work_queue (*virtax_at_away_work_queue)
extern wait_queue_head_t *virtax_at_away_room_queue;
#define virtax_away_room_queue (*virtax_at_away_room_queue)
extern atomic64_t *virtax_at_away_generation;
#define virtax_away_generation (*virtax_at_away_generation)
extern atomic_t *virtax_at_away_kicked;
#define virtax_away_kicked (*virtax_at_away_kicked)
extern atomic_t *virtax_at_away_flushing;
#define virtax_away_flushing (*virtax_at_away_flushing)
extern atomic_t *virtax_at_away_writers;
#define virtax_away_writers (*virtax_at_away_writers)
extern atomic_t *virtax_at_away_full;
#define virtax_away_full (*virtax_at_away_full)
extern spinlock_t *virtax_at_kept_lock;
#define virtax_kept_lock (*virtax_at_kept_lock)
extern struct virtax_kept_slot *virtax_at_kept;
#define virtax_kept virtax_at_kept
extern const struct vm_operations_struct *virtax_at_faults;
#else
extern struct mutex virtax_taking;
extern atomic64_t virtax_held, virtax_writing;
extern struct page *virtax_zero;
extern struct vfsmount *virtax_mount;
extern wait_queue_head_t virtax_away_work_queue, virtax_away_room_queue;
extern atomic64_t virtax_away_generation;
extern atomic_t virtax_away_kicked, virtax_away_flushing, virtax_away_writers, virtax_away_full;
extern spinlock_t virtax_kept_lock;
extern struct virtax_kept_slot virtax_kept[VIRTAX_KEPT];
#endif
#endif
