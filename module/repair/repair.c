/*
 * Rebuilds failed pages of the layers that machines share, and puts them back under the machines that run.
 *
 * The spares: for every 16 pages of a layer one page that is their XOR. A group takes every fourth page of 64, so that
 * neighbours are in different groups, and all of it is behind one bucket lock.
 *
 * All that is remembered is in `table`, outside virtax's own records, and only touched under the module's lock. A layer
 * with spares is not held: virtax says when one leaves its list, and its entry goes at that moment.
 *
 * Once a second a look at all layers finds those that machines use, whose pages never change again and that have no spares
 * yet, and makes them, the layer under the most machines first. The lock is only held to find the layer and to enter it:
 * meanwhile the layer is held, and its pages are read as virtax's own export reads them. Until then a layer has no protection.
 *
 * The races. A fault looks a page up and maps it under its region's bucket lock, and a copy-up copies under it too: a
 * repair holds that lock in every region over the layer, from before it unmaps the page until the new one is in the store.
 * Eviction, freeze and the two ends of a merge hold the big lock. Lock order is that of evict() in Away.zig.
 *
 * A checksum of every page is taken with the spares. A rebuilt page that does not match its own is never used: then, and when
 * a group has lost two pages, the page stays lost. It is marked as failed, and virtax maps, copies and hands out no page with
 * that mark (add.py puts the checks in), so a machine that asks for it ends and never reads something wrong. A spare that
 * fails is made anew.
 *
 * Linux is heard through a hook on memory_failure(). Not done yet: a page that a merge left in two layers is refused. Not covered: a reader of the store that holds no lock (an upload of the point), and
 * whoever holds a page by get_user_pages. `elsewhere` counts pages that somebody still held after the unmapping.
 */
#include <linux/crc32.h>
#include <linux/delay.h>
#include <linux/ftrace.h>
#include <linux/highmem.h>
#include <linux/ktime.h>
#include <linux/memory_hotplug.h>
#include <linux/mm.h>
#include <linux/rcupdate.h>
#include <linux/slab.h>
#include <linux/workqueue.h>

#include "virtax.h"
#include "repair.h"

#define MOST_REGIONS 256	/* as in Away.zig */
#define PATTERN 0xdb

static ulong limit_mib;
module_param(limit_mib, ulong, 0600);
MODULE_PARM_DESC(limit_mib, "the most memory all spares may take; a sixteenth of the server's memory unless it is set");
static bool protect = true;
static bool stopping;
static uint linger_ms;
module_param(linger_ms, uint, 0600);
MODULE_PARM_DESC(linger_ms, "for the test: wait this long in the middle of making a layer's spares, so that the layer can leave meanwhile");
static bool mend = true;
module_param(mend, bool, 0600);
MODULE_PARM_DESC(mend, "put a rebuilt page in place of a failed one; off only to see that the test notices");
static bool spoil;
module_param(spoil, bool, 0600);
MODULE_PARM_DESC(spoil, "for the test: overwrite a failed page before it is rebuilt, so that nothing can use what it held");

static uint harm;
module_param(harm, uint, 0600);
MODULE_PARM_DESC(harm, "for the test: 1 turns a bit of the spare before a page is rebuilt, 2 turns one of what is read of its neighbours");

#define TOLD(name, what) static ulong name; module_param(name, ulong, 0400); MODULE_PARM_DESC(name, what)
TOLD(layers, "layers that have spares");
TOLD(data_pages, "pages that the spares cover");
TOLD(spare_pages, "pages the spares take");
TOLD(waiting, "layers that machines use and that had no spares at the last look: not made yet, or over the limit");
TOLD(made, "layers that got spares since the module was loaded");
TOLD(given_up, "layers that left while their spares were made");
TOLD(making, "1 while spares are made");
TOLD(looks, "how often it was looked for such layers");
TOLD(hooked, "1 when failures are heard of");
TOLD(mended, "pages rebuilt and put back");
TOLD(spares_mended, "spares that failed and were made anew");
TOLD(refused, "failed pages of these layers that could not be rebuilt");
TOLD(elsewhere, "failed pages that somebody still held once they were unmapped");
TOLD(last_layer, "the number of the last failed page's layer, counted from 1 as the spares were made");
TOLD(last_index, "the last failed page's place in its layer");
TOLD(last_frame, "the page frame that took its place");
TOLD(last_spare, "the page frame of the spare it was rebuilt from");
TOLD(find_ns, "how long the last failed page was looked for");
TOLD(mend_ns, "how long the last repair took from there, all of it");
TOLD(wait_ns, "how long of that it waited for the regions' locks");
TOLD(zap_ns, "how long of that the unmapping took");
TOLD(longest_ns, "how long the spares of one layer took to make at most, in the background");
TOLD(locked_ns, "how long the big lock was held at most for finding or entering a layer");

/* Counted where pages are taken and given back, apart from the sums above, so that a spare left behind is seen. */
static atomic_t alive = ATOMIC_INIT(0);

static int alive_get(char *buffer, const struct kernel_param *param)
{
	return sysfs_emit(buffer, "%d\n", atomic_read(&alive));
}
static const struct kernel_param_ops alive_ops = { .get = alive_get };
module_param_cb(alive, &alive_ops, NULL, 0400);
MODULE_PARM_DESC(alive, "spare pages that exist now, those on their way out with them");

struct protected {
	struct protected *next;
	void *layer;
	struct xarray *store;
	struct page **spares;
	u32 *sums;			/* of each page, for as long as the layer is there */
	u64 pages, groups, data, taken, number;
	bool dropped;			/* its layer left while its spares were made */
};

static struct {
	struct protected *first;
	struct protected *making;	/* the one whose spares are being made, not in the list yet */
	struct protected *gone;		/* their spares still to be freed, with the lock not held */
	void *regions[MOST_REGIONS];
} table;

static u64 group_of(u64 index)
{
	return index / 64 * 4 + index % 4;
}

static u64 member(u64 group, u32 at)
{
	return group / 4 * 64 + group % 4 + 4 * at;
}

static void xor_page(struct page *to, struct page *from)
{
	u64 *into = kmap_local_page(to);
	u64 *add = kmap_local_page(from);
	u32 at;

	for (at = 0; at < PAGE_SIZE / sizeof(u64); at++)
		into[at] ^= add[at];
	kunmap_local(add);
	kunmap_local(into);
}

/* What is done with the sum of each page that is read: kept, or compared, or nothing. */
enum sums { KEEP, COMPARE, IGNORE };

static u32 sum_of(struct page *page)
{
	void *address = kmap_local_page(page);
	u32 sum = crc32c(~0, address, PAGE_SIZE);

	kunmap_local(address);
	return sum;
}

static void turn_bit(struct page *page)
{
	u8 *address = kmap_local_page(page);

	address[PAGE_SIZE / 3] ^= 4;
	kunmap_local(address);
}

static int take_in(struct protected *it, u64 index, struct page *page, struct page *to, enum sums sums)
{
	if (sums == KEEP)
		it->sums[index] = sum_of(page);
	else if (sums == COMPARE && it->sums[index] != sum_of(page))
		return -EBADMSG;
	xor_page(to, page);
	return 1;
}

/* XORs the page at `index` into `to`. 1, or 0 when the layer has none there, or an error when it cannot be used. */
static int xor_from(struct protected *it, u64 index, struct page *to, struct page *bounce, enum sums sums)
{
	struct page *page = virtax_store_get_ref(it->store, index);
	int found = 0;
	u64 away;

	if (page) {
		if (PageHWPoison(page)) {
			found = -EHWPOISON;
		} else if (page != virtax_zero_page()) {
			if (harm == 2 && sums != KEEP) {
				virtax_page_copy(bounce, page);
				turn_bit(bounce);
			}
			found = take_in(it, index, harm == 2 && sums != KEEP ? bounce : page, to, sums);
		}
		put_page(page);
		return found;
	}
	if (virtax_store_absent(it->store, index) || (!virtax_store_look(it->store, index, &away) && !away))
		return 0;
	if (!virtax_store_read(it->store, index, bounce))	/* put away: this copies it, wherever it is by now */
		return -EIO;
	return take_in(it, index, bounce, to, sums);
}

/* XORs the group's pages into `to`, all but the one at `without`. How many there were, or an error. */
static int xor_group(struct protected *it, u64 group, u64 without, struct page *to, struct page *bounce, enum sums sums)
{
	int found = 0, one;
	u32 at;

	for (at = 0; at < 16; at++) {
		u64 index = member(group, at);

		if (index == without || index >= it->pages)
			continue;
		one = xor_from(it, index, to, bounce, sums);
		if (one < 0)
			return one;
		found += one;
	}
	return found;
}

static struct page *spare_new(void)
{
	/* Spares never push out what others need: without easy memory the layer waits. */
	struct page *page = alloc_page(GFP_HIGHUSER | __GFP_ZERO | __GFP_NORETRY | __GFP_NOWARN);

	if (page)
		atomic_inc(&alive);
	return page;
}

static void spare_free(struct page *page)
{
	__free_page(page);
	atomic_dec(&alive);
}

static void free_protected(struct protected *it)
{
	u64 group;

	for (group = 0; it->spares && group < it->groups; group++) {
		if (it->spares[group])
			spare_free(it->spares[group]);
		cond_resched();
	}
	kvfree(it->sums);
	kvfree(it->spares);
	kfree(it);
}

static void free_gone(struct work_struct *unused)
{
	struct protected *it, *next;

	virtax_lock();
	it = table.gone;
	table.gone = NULL;
	virtax_unlock();
	for (; it; it = next) {
		next = it->next;
		free_protected(it);
	}
}
static DECLARE_WORK(freeing, free_gone);

/* Under the lock: the entry that `at` points to leaves the table. */
static void leave(struct protected **at)
{
	struct protected *it = *at;

	*at = it->next;
	layers--;
	data_pages -= it->data;
	spare_pages -= it->taken;
	it->next = table.gone;
	table.gone = it;
	schedule_work(&freeing);
}

/* virtax calls this under its lock when a layer leaves its list. */
void virtax_repair_gone(void *layer)
{
	struct protected **at;

	if (table.making && table.making->layer == layer)
		table.making->dropped = true;
	for (at = &table.first; *at; at = &(*at)->next)
		if ((*at)->layer == layer)
			return leave(at);
}

static struct protected *entry_of(void *layer)
{
	struct protected *it;

	for (it = table.first; it && it->layer != layer; it = it->next)
		;
	return it;
}

/* With no lock held. A group with a page that is lost already, or cannot be read, gets no spare. */
static int make_spares(struct protected *it, struct page *bounce)
{
	u64 group;

	it->spares = kvcalloc(it->groups, sizeof(*it->spares), GFP_KERNEL);
	it->sums = kvcalloc(it->pages, sizeof(*it->sums), GFP_KERNEL);
	if (!it->spares || !it->sums)
		return -ENOMEM;
	for (group = 0; group < it->groups; group++) {
		struct page *spare = spare_new();
		int found = spare ? xor_group(it, group, U64_MAX, spare, bounce, KEEP) : -ENOMEM;

		if (!spare)
			return -ENOMEM;
		if (found > 0) {
			it->spares[group] = spare;
			it->taken++;
			it->data += found;
		} else {
			spare_free(spare);
		}
		if (READ_ONCE(stopping) || READ_ONCE(it->dropped))
			return -EINTR;
		if (group == it->groups / 2 && linger_ms)
			msleep(linger_ms);
		cond_resched();
	}
	return 0;
}

static u64 limit(void)
{
	return limit_mib << (20 - PAGE_SHIFT);
}

/* Under the lock: the layer without spares that most machines use, of those whose spares fit under the limit. */
static void *next_layer(void)
{
	void *layer = NULL, *best = NULL;
	u32 most = 0;

	waiting = 0;
	while ((layer = virtax_repair_layers(layer))) {
		u32 under = virtax_repair_under(layer);
		u64 pages, held, away;

		if (!under || !virtax_repair_steady(layer) || entry_of(layer))
			continue;
		waiting++;
		virtax_store_counts(virtax_repair_store(layer, &pages), &held, &away);
		if (under > most && spare_pages + min(DIV_ROUND_UP(pages, 64) * 4, held + away) <= limit()) {
			best = layer;
			most = under;
		}
	}
	return best;
}

/* Under the lock: an entry for the next layer, with the layer held, or NULL when there is none or no memory. */
static struct protected *begin(void)
{
	void *layer = next_layer();
	struct protected *it = layer ? kzalloc(sizeof(*it), GFP_KERNEL) : NULL;

	if (!it)
		return NULL;
	it->layer = layer;
	it->store = virtax_repair_store(layer, &it->pages);
	it->groups = DIV_ROUND_UP(it->pages, 64) * 4;
	virtax_repair_hold(layer);
	table.making = it;
	making = 1;
	return it;
}

/* Under the lock. Whether it is in the list now. */
static bool enter(struct protected *it, int error)
{
	table.making = NULL;
	making = 0;
	if (it->dropped)
		given_up++;
	if (error || it->dropped)
		return false;
	it->number = ++made;
	it->next = table.first;
	table.first = it;
	layers++;
	waiting--;
	data_pages += it->data;
	spare_pages += it->taken;
	return true;
}

static void unlock_since(u64 began)
{
	locked_ns = max_t(u64, locked_ns, ktime_get_ns() - began);
	virtax_unlock();
}

static bool protect_next(struct page *bounce)
{
	struct protected *it;
	u64 began, took;
	bool entered;
	void *layer;
	int error;

	virtax_lock();
	began = ktime_get_ns();
	while (table.first && spare_pages > limit())
		leave(&table.first);
	it = begin();
	unlock_since(began);
	if (!it)
		return false;
	layer = it->layer;
	took = ktime_get_ns();
	error = make_spares(it, bounce);
	took = ktime_get_ns() - took;
	virtax_lock();
	began = ktime_get_ns();
	entered = enter(it, error);
	if (entered)
		longest_ns = max_t(u64, longest_ns, took);
	unlock_since(began);
	if (!entered)
		free_protected(it);
	virtax_repair_put(layer);	/* frees it, if virtax let go of it meanwhile */
	return error != -ENOMEM;
}

static void look(struct work_struct *unused);
static DECLARE_DELAYED_WORK(looking, look);

static void look(struct work_struct *unused)
{
	struct page *bounce = alloc_page(GFP_KERNEL);

	while (bounce && READ_ONCE(protect) && !READ_ONCE(stopping) && protect_next(bounce))
		;
	if (bounce)
		__free_page(bounce);
	looks++;
	if (!READ_ONCE(stopping))
		queue_delayed_work(system_unbound_wq, &looking, HZ);
}

static void protect_none(void)
{
	virtax_lock();
	if (table.making)
		table.making->dropped = true;
	while (table.first)
		leave(&table.first);
	virtax_unlock();
}

static int protect_set(const char *value, const struct kernel_param *param)
{
	int error = param_set_bool(value, param);

	if (!error && !protect)
		protect_none();
	return error;
}

static const struct kernel_param_ops protect_ops = { .set = protect_set, .get = param_get_bool };
module_param_cb(protect, &protect_ops, &protect, 0600);
MODULE_PARM_DESC(protect, "make spares for the layers that machines use; switched off, all spares go");

static struct protected *find(struct page *page, unsigned long *index)
{
	struct protected *it;
	void *entry;

	for (it = table.first; it; it = it->next)
		xa_for_each(it->store, *index, entry)
			if (entry == page)
				return it;
	return NULL;
}

/* Whether no other layer has the very same page: a merge can leave it in two. */
static int only_there(struct protected *it, struct page *page, u64 index)
{
	void *layer = NULL;
	u64 pages;

	while ((layer = virtax_repair_layers(layer)))
		if (layer != it->layer && virtax_store_get(virtax_repair_store(layer, &pages), index) == page)
			return -EBUSY;
	return virtax_repair_steady(it->layer) ? 0 : -EBUSY;
}

/* With the page unmapped and every region's bucket held. */
static int replace(struct protected *it, struct page *lost, u64 index, struct page *fresh, struct page *bounce)
{
	struct page *spare = it->spares[group_of(index)];
	int found;

	if (!spare || PageHWPoison(spare))
		return -EIO;
	last_spare = page_to_pfn(spare);
	if (harm == 1)
		turn_bit(spare);
	found = xor_group(it, group_of(index), index, fresh, bounce, IGNORE);
	if (found < 0)
		return found;
	xor_page(fresh, spare);
	if (sum_of(fresh) != it->sums[index])
		return -EBADMSG;
	/* The store's reference to the lost page is kept for ever, so that Linux never hands it out again. */
	return xa_cmpxchg(it->store, index, lost, fresh, GFP_KERNEL) == lost ? 0 : -EAGAIN;
}

/* Under the lock: takes the page from every machine, rebuilds it and puts the new one in its place. */
static int repair(struct protected *it, struct page *lost, u64 index, struct page *fresh, struct page *bounce)
{
	u32 count = virtax_repair_regions(it->layer, table.regions), bucket = virtax_repair_bucket(index), at;
	u64 began = ktime_get_ns(), locked;
	int error = 0;

	if (count > MOST_REGIONS)
		return -E2BIG;
	for (at = 0; at < count; at++)
		virtax_bucket_lock(virtax_repair_buckets(table.regions[at]), bucket);
	locked = ktime_get_ns();
	wait_ns = locked - began;
	for (at = 0; at < count; at++)
		virtax_repair_zap(table.regions[at], index);
	zap_ns = ktime_get_ns() - locked;
	if (page_count(lost) != 1)
		elsewhere++;
	/* A real failure takes the content before anybody can act. Here it goes once no machine can read it: one that
	 * read it earlier would have got the pattern, where a real chip raises an alarm. */
	if (spoil)
		memset_page(lost, 0, PATTERN, PAGE_SIZE);
	if (mend)
		error = replace(it, lost, index, fresh, bounce);
	for (at = count; at-- > 0;)
		virtax_bucket_unlock(virtax_repair_buckets(table.regions[at]), bucket);
	return error;
}

/* A spare that failed is made anew from its group, whose pages must all be what they were. */
static int mend_spare(struct page *lost, struct page *fresh, struct page *bounce)
{
	struct protected *it;
	u64 group;
	int found;

	for (it = table.first; it; it = it->next)
		for (group = 0; group < it->groups; group++)
			if (it->spares[group] == lost)
				goto here;
	return -ENOENT;
here:
	SetPageHWPoison(lost);	/* so that Linux never hands it out once it is free */
	found = fresh && bounce ? xor_group(it, group, U64_MAX, fresh, bounce, COMPARE) : -ENOMEM;
	it->spares[group] = found > 0 ? fresh : NULL;
	spare_free(lost);
	if (found <= 0) {
		it->taken--;
		spare_pages--;
		refused++;
		pr_err("virtax_host: a spare was lost and cannot be made anew (%d)\n", found);
		return -EIO;
	}
	atomic_inc(&alive);
	spares_mended++;
	return 0;
}

/* A failed page, before Linux deals with it. 0 when it is rebuilt, -ENOENT when it is in no layer with spares. */
static int mend_page(unsigned long pfn)
{
	struct page *lost = pfn_to_online_page(pfn), *fresh, *bounce;
	u64 began, found;
	struct protected *it;
	unsigned long index;
	int error = -ENOENT;

	if (!lost || lost == virtax_zero_page())
		return -ENOENT;
	fresh = virtax_page_new();
	bounce = alloc_page(GFP_KERNEL);
	virtax_lock();
	began = ktime_get_ns();
	it = find(lost, &index);
	if (!it) {
		error = mend_spare(lost, fresh, bounce);
		if (!error)
			fresh = NULL;
		goto out;
	}
	found = ktime_get_ns();
	find_ns = found - began;
	last_layer = it->number;
	last_index = index;
	last_frame = last_spare = wait_ns = zap_ns = 0;
	if (mend)
		SetPageHWPoison(lost);	/* no group is rebuilt from it, and nobody is given it */
	error = fresh && bounce ? only_there(it, lost, index) : -ENOMEM;
	if (!error)
		error = repair(it, lost, index, fresh, bounce);
	mend_ns = ktime_get_ns() - found;
	if (error) {
		refused++;
		pr_err("virtax_host: page %#lx of a layer (frame %#lx) was lost and cannot be rebuilt (%d)\n", index, pfn, error);
		error = -EIO;
	} else if (mend) {
		mended++;
		last_frame = page_to_pfn(fresh);
		fresh = NULL;
	}
out:
	virtax_unlock();
	if (fresh)
		__free_page(fresh);
	if (bounce)
		__free_page(bounce);
	return error;
}

/* How many calls of memory_failure() are in our code. */
static atomic_t answering = ATOMIC_INIT(0);

static int answer_failure(unsigned long pfn, int flags)
{
	int answer = mend_page(pfn);

	if (answer == -ENOENT)
		answer = memory_failure(pfn, flags);
	atomic_dec(&answering);	/* after the call, so that it is no jump and the hook sees that it comes from here */
	return answer;
}

static void notrace hook(unsigned long ip, unsigned long parent, struct ftrace_ops *ops, struct ftrace_regs *registers)
{
	if (within_module(parent, THIS_MODULE))
		return;
	atomic_inc(&answering);
	ftrace_regs_set_instruction_pointer(registers, (unsigned long)answer_failure);
}

static struct ftrace_ops hook_ops = {
	.func = hook,
#ifdef CONFIG_DYNAMIC_FTRACE_WITH_ARGS
	.flags = FTRACE_OPS_FL_IPMODIFY,
#else
	.flags = FTRACE_OPS_FL_IPMODIFY | FTRACE_OPS_FL_SAVE_REGS,
#endif
};

/* Without the hook virtax runs as it always did, and says so. */
void virtax_repair_start(void)
{
	int error = ftrace_set_filter_ip(&hook_ops, (unsigned long)memory_failure, 0, 0);

	if (!error)
		error = register_ftrace_function(&hook_ops);
	if (error) {
		pr_err("virtax_host: failures of memory are not heard of (%d), so no page is repaired\n", error);
		return;
	}
	hooked = 1;
	if (!limit_mib)
		limit_mib = totalram_pages() >> (20 - PAGE_SHIFT) >> 4;
	queue_delayed_work(system_unbound_wq, &looking, HZ);
}

void virtax_repair_exit(void)
{
	WRITE_ONCE(stopping, true);
	if (hooked) {
		unregister_ftrace_function(&hook_ops);
		while (atomic_read(&answering))
			msleep(1);
		synchronize_rcu_tasks();	/* the last of them has left our code */
	}
	cancel_delayed_work_sync(&looking);
	protect_none();
	flush_work(&freeing);
}
