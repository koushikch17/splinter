/*
 * A small test, not the product: rebuilds a failed page of a shared layer and puts it back under the machines that run.
 *
 * The spare: for every 16 pages of the layer one page that is their XOR. A group takes every fourth page of 64, so that
 * neighbours are in different groups, and all of it is behind one bucket lock.
 *
 * Simple steps taken here: one layer at a time has a spare, made when asked for; the module's big lock is held while the
 * spare is made and during a repair; the failed page is looked for by walking the whole layer.
 *
 * The races. A fault looks a page up and maps it under its region's bucket lock, and a copy-up copies under it too: a
 * repair holds that lock in every region over the layer, from before it unmaps the page until the new one is in the store.
 * Eviction, freeze and the two ends of a merge hold the big lock. Lock order is that of evict() in Away.zig.
 * Not covered: a reader of the store that holds no lock (an upload of the point), and whoever holds a page by
 * get_user_pages. `elsewhere` counts pages that somebody still held after the unmapping.
 */
#include <linux/highmem.h>
#include <linux/ktime.h>
#include <linux/memory_hotplug.h>
#include <linux/slab.h>

#include "virtax.h"

void *virtax_mend_layers(void *before);
void *virtax_mend_store(void *layer, u64 *pages);
bool virtax_mend_steady(void *layer);
u32 virtax_mend_regions(void *layer, void **into);
void *virtax_mend_table(void *region);
void virtax_mend_zap(void *region, u64 index);
u32 virtax_mend_bucket(u64 index);
int virtax_mend(unsigned long pfn);
void virtax_mend_exit(void);

#define MOST_REGIONS 256	/* as in Away.zig */
#define PATTERN 0xdb

static bool mend = true;
module_param(mend, bool, 0600);
MODULE_PARM_DESC(mend, "put a rebuilt page in place of a failed one; off only to see that the test notices");
static bool spoil;
module_param(spoil, bool, 0600);
MODULE_PARM_DESC(spoil, "for the test: overwrite a failed page before it is rebuilt, so that nothing can use what it held");

#define TOLD(name, what) static ulong name; module_param(name, ulong, 0400); MODULE_PARM_DESC(name, what)
TOLD(mended, "pages rebuilt and put back");
TOLD(refused, "failed pages of the layer that could not be rebuilt");
TOLD(elsewhere, "failed pages that somebody still held once they were unmapped");
TOLD(data_pages, "pages of the layer that the spare covers");
TOLD(spare_pages, "pages the spare takes");
TOLD(spare_ns, "how long the spare took to make");
TOLD(find_ns, "how long the last failed page was looked for");
TOLD(mend_ns, "how long the last repair took from there, with its locks");
TOLD(last_index, "the last failed page's place in the layer");
TOLD(last_frame, "the page frame that took its place");

/* All under the module's lock. */
static void *kept_layer;
static struct xarray *kept_store;
static struct page **spares;
static u64 spare_count;
static void *regions[MOST_REGIONS];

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

static void drop_spares(void)
{
	u64 group;

	for (group = 0; group < spare_count; group++)
		if (spares[group])
			__free_page(spares[group]);
	kvfree(spares);
	spares = NULL;
	kept_layer = NULL;
	kept_store = NULL;
	spare_count = data_pages = spare_pages = 0;
}

static bool find_in(struct xarray *store, struct page *page, unsigned long *index)
{
	void *entry;

	xa_for_each(store, *index, entry)
		if (entry == page)
			return true;
	return false;
}

static int make_spares(struct page *page)
{
	struct page *bounce = alloc_page(GFP_KERNEL);
	u64 began = ktime_get_ns(), pages, group;
	unsigned long index;
	void *layer = NULL;
	int found = 0;

	if (!bounce)
		return -ENOMEM;
	while ((layer = virtax_mend_layers(layer)))
		if (virtax_mend_steady(layer) && find_in(virtax_mend_store(layer, &pages), page, &index))
			break;
	if (!layer) {
		__free_page(bounce);
		return -ENOENT;
	}
	kept_layer = layer;
	kept_store = virtax_mend_store(layer, &pages);
	spare_count = DIV_ROUND_UP(pages, 64) * 4;
	spares = kvcalloc(spare_count, sizeof(*spares), GFP_KERNEL);
	if (!spares) {
		spare_count = 0;
		found = -ENOMEM;
	}
	for (group = 0; group < spare_count; group++) {
		struct page *spare = virtax_page_new();

		found = spare ? xor_group(kept_store, group, U64_MAX, spare, bounce) : -ENOMEM;
		if (found > 0) {
			spares[group] = spare;
			spare_pages++;
			data_pages += found;
		} else if (spare) {
			__free_page(spare);
		}
		if (found < 0)
			break;
		cond_resched();
	}
	__free_page(bounce);
	if (found < 0) {
		drop_spares();
		return found;
	}
	spare_ns = ktime_get_ns() - began;
	pr_info("virtax_host: a spare of %lu pages for %lu pages of a layer, made in %lu us\n", spare_pages, data_pages, spare_ns / 1000);
	return 0;
}

static int protect_set(const char *value, const struct kernel_param *param)
{
	struct page *page = NULL;
	unsigned long pfn;
	int error = kstrtoul(value, 0, &pfn);

	if (error)
		return error;
	if (pfn) {
		page = pfn_to_online_page(pfn);
		if (!page)
			return -EINVAL;
	}
	virtax_lock();
	drop_spares();
	if (page)
		error = make_spares(page);
	virtax_unlock();
	return error;
}

static const struct kernel_param_ops protect_ops = { .set = protect_set };
module_param_cb(protect, &protect_ops, NULL, 0200);
MODULE_PARM_DESC(protect, "makes the spare for the layer that holds this page frame; 0 lets it go");

/* Whether the layer is still there, and no other layer has the very same page: a merge can leave it in two. */
static int layer_fits(struct page *page, u64 index)
{
	void *layer = NULL;
	bool there = false;
	u64 pages;

	while ((layer = virtax_mend_layers(layer))) {
		struct xarray *store = virtax_mend_store(layer, &pages);

		if (layer == kept_layer)
			there = virtax_mend_steady(layer);
		else if (virtax_store_get(store, index) == page)
			return -EBUSY;
	}
	return there ? 0 : -EBUSY;
}

static bool layer_listed(void)
{
	void *layer = NULL;
	u64 pages;

	while ((layer = virtax_mend_layers(layer)))
		if (layer == kept_layer)
			return virtax_mend_store(layer, &pages) == kept_store;
	return false;
}

/* With the page unmapped and every region's bucket held. */
static int replace(struct page *lost, u64 index, struct page *fresh, struct page *bounce)
{
	struct page *spare = spares[group_of(index)];
	int found;

	if (!spare || PageHWPoison(spare))
		return -EIO;
	found = xor_group(kept_store, group_of(index), index, fresh, bounce);
	if (found < 0)
		return found;
	xor_page(fresh, spare);
	if (xa_cmpxchg(kept_store, index, lost, fresh, GFP_KERNEL) != lost)
		return -EAGAIN;
	/* The store's reference to the lost page is kept for ever, so that Linux never hands it out again. */
	return 0;
}

/* Called for a failed page before Linux deals with it. -ENOENT: it is none of ours. */
int virtax_mend(unsigned long pfn)
{
	struct page *lost = pfn_to_online_page(pfn), *fresh, *bounce;
	u64 began = ktime_get_ns(), found;
	unsigned long index;
	u32 count, at, bucket;
	int error = -ENOENT;

	if (!lost || lost == virtax_zero_page())
		return -ENOENT;
	fresh = virtax_page_new();
	bounce = alloc_page(GFP_KERNEL);
	virtax_lock();
	if (!kept_layer || !layer_listed() || !find_in(kept_store, lost, &index))
		goto out;
	found = ktime_get_ns();
	find_ns = found - began;
	last_index = index;
	last_frame = 0;
	SetPageHWPoison(lost);	/* no group is rebuilt from it, and Linux never hands it out */
	error = fresh && bounce ? layer_fits(lost, index) : -ENOMEM;
	count = error ? 0 : virtax_mend_regions(kept_layer, regions);
	if (count > MOST_REGIONS)
		error = -E2BIG;
	if (error)
		goto told;
	bucket = virtax_mend_bucket(index);
	for (at = 0; at < count; at++)
		virtax_bucket_lock(virtax_mend_table(regions[at]), bucket);
	for (at = 0; at < count; at++)
		virtax_mend_zap(regions[at], index);
	if (page_count(lost) != 1)
		elsewhere++;
	/* A real failure takes the content before anybody can act. Here it goes once no machine can read it: one that
	 * read it earlier would have got the pattern, where a real chip raises an alarm. */
	if (spoil) {
		void *address = kmap_local_page(lost);

		memset(address, PATTERN, PAGE_SIZE);
		kunmap_local(address);
	}
	if (mend)
		error = replace(lost, index, fresh, bounce);
	for (at = count; at-- > 0;)
		virtax_bucket_unlock(virtax_mend_table(regions[at]), bucket);
told:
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

void virtax_mend_exit(void)
{
	virtax_lock();
	drop_spares();
	virtax_unlock();
}
