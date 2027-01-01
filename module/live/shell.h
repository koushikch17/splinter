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
