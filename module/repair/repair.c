/*
 * Rebuilds failed pages of the layers that machines share, and puts them back under the machines that run.
 *
 * The spares: for every 16 pages of a layer one page that is their XOR. A group takes every fourth page of 64, so that
 * neighbours are in different groups, and all of it is behind one bucket lock.
 *
 * All that is remembered is in `table`, outside virtax's own records, and only touched under the module's lock. A layer
 * with spares is not held: virtax says when one leaves its list, and its entry goes at that moment.
 *
 * The races. A fault looks a page up and maps it under its region's bucket lock, and a copy-up copies under it too: a
 * repair holds that lock in every region over the layer, from before it unmaps the page until the new one is in the store.
 * Eviction, freeze and the two ends of a merge hold the big lock. Lock order is that of evict() in Away.zig.
 *
 * Not done yet: spares are made when asked for, and the big lock is held while those of one layer are made. A page that a
 * merge left in two layers is refused. Not covered: a reader of the store that holds no lock (an upload of the point), and
 * whoever holds a page by get_user_pages. `elsewhere` counts pages that somebody still held after the unmapping.
 */
#include <linux/highmem.h>
#include <linux/ktime.h>
#include <linux/memory_hotplug.h>
#include <linux/slab.h>
#include <linux/workqueue.h>

#include "virtax.h"
#include "repair.h"

#define MOST_REGIONS 256	/* as in Away.zig */
#define PATTERN 0xdb

static bool mend = true;
module_param(mend, bool, 0600);
MODULE_PARM_DESC(mend, "put a rebuilt page in place of a failed one; off only to see that the test notices");
static bool spoil;
module_param(spoil, bool, 0600);
MODULE_PARM_DESC(spoil, "for the test: overwrite a failed page before it is rebuilt, so that nothing can use what it held");

#define TOLD(name, what) static ulong name; module_param(name, ulong, 0400); MODULE_PARM_DESC(name, what)
TOLD(layers, "layers that have spares");
TOLD(data_pages, "pages that the spares cover");
TOLD(spare_pages, "pages the spares take");
TOLD(mended, "pages rebuilt and put back");
TOLD(refused, "failed pages of these layers that could not be rebuilt");
TOLD(elsewhere, "failed pages that somebody still held once they were unmapped");
TOLD(last_layer, "the number of the last failed page's layer, counted from 1 as the spares were made");
TOLD(last_index, "the last failed page's place in its layer");
TOLD(last_frame, "the page frame that took its place");
TOLD(find_ns, "how long the last failed page was looked for");
TOLD(mend_ns, "how long the last repair took from there, all of it");
TOLD(wait_ns, "how long of that it waited for the regions' locks");
TOLD(zap_ns, "how long of that the unmapping took");
TOLD(longest_ns, "how long the spares of one layer took to make at most, with the big lock held");

struct protected {
	struct protected *next;
	void *layer;
	struct xarray *store;
	struct page **spares;
	u64 groups, data, taken, number;
};

static struct {
	struct protected *first;
	struct protected *gone;		/* their spares still to be freed, with the lock not held */
	u64 made;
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

/* XORs the group's pages into `to`, all but the one at `without`. How many there were, or an error when one cannot be read. */
static int xor_group(struct xarray *store, u64 group, u64 without, struct page *to, struct page *bounce)
{
	int found = 0;
	u32 at;

	for (at = 0; at < 16; at++) {
		u64 index = member(group, at), away;
		struct page *page;

		if (index == without)
			continue;
		page = virtax_store_look(store, index, &away);
		if (!page && !(u32)away)
			continue;	/* the layer has no page there */
		if (!page)
			page = virtax_store_read(store, index, bounce);
		if (!page)
			return -EIO;
		if (PageHWPoison(page))
			return -EHWPOISON;
		if (page == virtax_zero_page())
			continue;
		xor_page(to, page);
		found++;
	}
	return found;
}

static void free_protected(struct protected *it)
{
	u64 group;

	for (group = 0; group < it->groups; group++) {
		if (it->spares[group])
			__free_page(it->spares[group]);
		cond_resched();
	}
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

static int make_spares(struct protected *it, struct page *bounce)
{
	u64 group;

	for (group = 0; group < it->groups; group++) {
		struct page *spare = virtax_page_new();
		int found = spare ? xor_group(it->store, group, U64_MAX, spare, bounce) : -ENOMEM;

		if (found > 0) {
			it->spares[group] = spare;
			it->taken++;
			it->data += found;
		} else if (spare) {
			__free_page(spare);
		}
		if (found < 0)
			return found;
		cond_resched();
	}
	return 0;
}

static int protect_layer(void *layer, struct page *bounce)
{
	struct protected *it = kzalloc(sizeof(*it), GFP_KERNEL);
	u64 began = ktime_get_ns(), pages;
	int error;

	if (!it)
		return -ENOMEM;
	it->layer = layer;
	it->store = virtax_repair_store(layer, &pages);
	it->groups = DIV_ROUND_UP(pages, 64) * 4;
	it->spares = kvcalloc(it->groups, sizeof(*it->spares), GFP_KERNEL);
	if (!it->spares)
		it->groups = 0;
	error = it->spares ? make_spares(it, bounce) : -ENOMEM;
	if (error) {
		free_protected(it);
		return error;
	}
	it->number = ++table.made;
	it->next = table.first;
	table.first = it;
	layers++;
	data_pages += it->data;
	spare_pages += it->taken;
	longest_ns = max_t(u64, longest_ns, ktime_get_ns() - began);
	return 0;
}

/* Spares for every layer that has none and whose pages never change again. The lock is let go after each layer. */
static int protect_all(void)
{
	struct page *bounce = alloc_page(GFP_KERNEL);
	void *layer;
	int error = 0;

	if (!bounce)
		return -ENOMEM;
	do {
		virtax_lock();
		for (layer = virtax_repair_layers(NULL); layer; layer = virtax_repair_layers(layer))
			if (virtax_repair_steady(layer) && !entry_of(layer))
				break;
		if (layer)
			error = protect_layer(layer, bounce);
		virtax_unlock();
	} while (layer && !error);
	__free_page(bounce);
	return error;
}

static void protect_none(void)
{
	virtax_lock();
	while (table.first)
		leave(&table.first);
	virtax_unlock();
}

static int protect_set(const char *value, const struct kernel_param *param)
{
	bool on;
	int error = kstrtobool(value, &on);

	if (error)
		return error;
	if (on)
		return protect_all();
	protect_none();
	return 0;
}

static const struct kernel_param_ops protect_ops = { .set = protect_set };
module_param_cb(protect, &protect_ops, NULL, 0200);
MODULE_PARM_DESC(protect, "1 makes spares for every layer there is now, 0 lets them all go");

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
	found = xor_group(it->store, group_of(index), index, fresh, bounce);
	if (found < 0)
		return found;
	xor_page(fresh, spare);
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

int virtax_mend(unsigned long pfn)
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
	if (!it)
		goto out;
	found = ktime_get_ns();
	find_ns = found - began;
	last_layer = it->number;
	last_index = index;
	last_frame = wait_ns = zap_ns = 0;
	SetPageHWPoison(lost);	/* no group is rebuilt from it, and Linux never hands it out */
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
EXPORT_SYMBOL_GPL(virtax_mend);

void virtax_repair_exit(void)
{
	protect_none();
	flush_work(&freeing);
}
