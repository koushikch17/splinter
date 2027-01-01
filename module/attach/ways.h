/*
 * Stock's ways in. Its functions are patched to come to the shell, so its own
 * code is entered just past the patch: a direct call into the middle of a
 * function, set when a virtax_host is found. A direct call, because Linux can
 * forbid a jump through a pointer to such a place (IBT).
 */
#include <linux/static_call.h>

#define STOCK_WAYS(WAY) \
	WAY(vm_fault_t, virtax_memory_fault, memory_fault, (struct vm_fault *a), (a)) \
	WAY(vm_fault_t, virtax_memory_mkwrite, memory_mkwrite, (struct vm_fault *a), (a)) \
	WAY(vm_fault_t, virtax_memory_map_pages, memory_map_pages, (struct vm_fault *a, pgoff_t b, pgoff_t c), (a, b, c)) \
	WAY(int, virtax_memory_open, memory_open, (struct inode *a, struct file *b), (a, b)) \
	WAY(int, virtax_memory_release, memory_release, (struct inode *a, struct file *b), (a, b)) \
	WAY(long, virtax_memory_unlocked_ioctl, memory_ioctl, (struct file *a, unsigned int b, unsigned long c), (a, b, c)) \
	WAY(int, virtax_memory_mmap, memory_mmap, (struct file *a, struct vm_area_struct *b), (a, b)) \
	WAY(long, virtax_control_unlocked_ioctl, control_ioctl, (struct file *a, unsigned int b, unsigned long c), (a, b, c)) \
	WAY(int, virtax_storage_device_open, storage_open, (struct inode *a, struct file *b), (a, b)) \
	WAY(int, virtax_storage_release, storage_release, (struct inode *a, struct file *b), (a, b)) \
	WAY(long, virtax_storage_unlocked_ioctl, storage_ioctl, (struct file *a, unsigned int b, unsigned long c), (a, b, c)) \
	WAY(ssize_t, virtax_storage_read, storage_read, (struct file *a, char __user *b, size_t c, loff_t *d), (a, b, c, d)) \
	WAY(ssize_t, virtax_storage_write, storage_write, (struct file *a, const char __user *b, size_t c, loff_t *d), (a, b, c, d)) \
	WAY(u64, virtax_away_work, brain_away_work, (void), ()) \
	WAY(void, virtax_away_flush, brain_away_flush, (void), ()) \
	WAY(bool, virtax_away_listed, brain_away_listed, (void), ()) \
	WAY(void, virtax_away_stop, away_stop, (void), ())
#define STOCK_CALL(type, name, ours, takes, gives)					\
	static type ours takes;								\
	type shape_##name takes;							\
	DEFINE_STATIC_CALL_NULL(to_##name, shape_##name);				\
	static type stock_##name takes { return static_call(to_##name) gives; }
STOCK_WAYS(STOCK_CALL)

static const struct file_operations stock_control = { .unlocked_ioctl = stock_virtax_control_unlocked_ioctl };
static const struct file_operations stock_memory = { .open = stock_virtax_memory_open, .release = stock_virtax_memory_release,
	.unlocked_ioctl = stock_virtax_memory_unlocked_ioctl, .mmap = stock_virtax_memory_mmap };
static const struct file_operations stock_storage = { .open = stock_virtax_storage_device_open, .release = stock_virtax_storage_release,
	.unlocked_ioctl = stock_virtax_storage_unlocked_ioctl, .read = stock_virtax_storage_read, .write = stock_virtax_storage_write };
static const struct vm_operations_struct stock_faults = { .fault = stock_virtax_memory_fault, .map_pages = stock_virtax_memory_map_pages,
	.page_mkwrite = stock_virtax_memory_mkwrite };
static bool stock_leaving;		/* nobody in stock reads it: whoever waits there for room goes on waiting */
static const struct virtax_brain stock_brain = { .leaving = &stock_leaving, .control = &stock_control, .memory = &stock_memory,
	.storage = &stock_storage, .faults = &stock_faults, .away_work = stock_virtax_away_work, .away_flush = stock_virtax_away_flush,
	.away_listed = stock_virtax_away_listed };
static bool left;		/* the virtax_host that this was made for is gone: whatever is loaded since runs its own code */
