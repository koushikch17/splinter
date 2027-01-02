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
 * Eviction, freeze and the two ends of a merge hold the big lock. Lock order is that of evict() in Away.zig. A page is marked
 * as failed only with those locks held, so that no fault is refused a page that is about to be replaced.
 *
 * A merge gathers the very pages of its layers into a new one, with no lock held. So a page can lie in several layers, and
 * the new page is put into each. And the merge may have taken the lost page into the layer that nobody sees yet: a page
 * replaced while a merge runs is remembered in `table.replaced`, and put right when the merged layer is listed.
 *
 * A checksum of every page is taken with the spares. A rebuilt page that does not match its own is never used: then, and when
 * a group has lost two pages, the page stays lost. It is marked as failed, and virtax maps, copies and hands out no page with
 * that mark (add.py puts the checks in), so a machine that asks for it ends and never reads something wrong. A spare that
 * fails is made anew.
 *
 * A second page may be broken, and nobody knows it yet. An ordinary read of it in here would stop the whole server. So every
 * page and every spare is first copied with copy_mc_highpage(), which gives an error then and tells Linux of the page, and
 * only the copy is used. The processor must be able to do that; on one that is not, nothing is protected.
 *
 * Linux is heard through a hook on memory_failure(). Refused: a page under more than 256 machines. Who reads a page with no
 * lock (an upload of a point) and meets a failed one looks again for a while. `elsewhere` counts pages that somebody still
 * held after the unmapping.
 */
#include <linux/crc32.h>
#include <linux/delay.h>
#include <linux/ftrace.h>
#include <linux/highmem.h>
#include <linux/ktime.h>
#include <linux/memory_hotplug.h>
#include <linux/mm.h>
#include <linux/rcupdate.h>
#include <linux/set_memory.h>
#include <linux/slab.h>
#include <linux/sort.h>
#include <linux/workqueue.h>

#include "virtax.h"
#include "repair.h"

#define MOST_REGIONS 256	/* as in Away.zig */
#define MOST_HOLDERS 8		/* layers that have the same page: those of a merge, for the moment until virtax forgets them */
#define PATTERN 0xdb

static ulong limit_mib;
module_param(limit_mib, ulong, 0600);
MODULE_PARM_DESC(limit_mib, "the most memory all spares may take; a sixteenth of the server's memory unless it is set");
static bool protect = true;
static bool stopping;
static uint linger_ms;
module_param(linger_ms, uint, 0600);
MODULE_PARM_DESC(linger_ms, "for the test: wait this long in the middle of making a layer's spares, so that the layer can leave meanwhile");
static uint merge_linger_ms;
module_param(merge_linger_ms, uint, 0600);
MODULE_PARM_DESC(merge_linger_ms, "for the test: a merge waits this long once it has gathered its pages");
static bool mend = true;
module_param(mend, bool, 0600);
MODULE_PARM_DESC(mend, "put a rebuilt page in place of a failed one; off only to see that the test notices");
static bool spoil;
module_param(spoil, bool, 0600);
MODULE_PARM_DESC(spoil, "for the test: overwrite a failed page before it is rebuilt, so that nothing can use what it held");

static uint harm;
module_param(harm, uint, 0600);
MODULE_PARM_DESC(harm, "for the test: 1 turns a bit of the spare before a page is rebuilt, 2 turns one of what is read of its neighbours, 3 reads pages in the ordinary way, which an unreadable one turns into a crash");

static bool unreadable;
module_param(unreadable, bool, 0600);
MODULE_PARM_DESC(unreadable, "for the demo: a failed page that was not rebuilt cannot be read any more, as in a real broken chip. Otherwise a simulated failure leaves it readable");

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
static ulong refused; module_param_named(pages_lost, refused, ulong, 0400); MODULE_PARM_DESC(pages_lost, "failed pages of these layers that could not be rebuilt");
TOLD(failed, "failures heard of: the sum of mended, pages_lost, no_spare, on_the_way, spares_mended, spares_lost, not_ours and unmended");
TOLD(no_spare, "failed pages of a layer that had no spares yet, or of a machine's own memory: lost, and left to Linux");
TOLD(on_the_way, "failed pages on their way to the put-away file, which had their content already: nothing was lost");
TOLD(spares_lost, "spares that failed and could not be made anew");
TOLD(not_ours, "failed pages that virtax did not have, left to Linux");
TOLD(unmended, "for the test: failed pages left as they were while mend was off");
TOLD(shared, "pages put back into more than one layer, as a merge had just left them in several");
TOLD(merges, "merged layers that virtax listed");
TOLD(handed_over, "lost pages that a merge had gathered, replaced when its layer was listed");
TOLD(again, "pages that failed again while one merge ran");
TOLD(unread, "pages and spares that could not be read while others were rebuilt or spares were made");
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

/* A page replaced while a merge ran. */
struct replaced {
	struct replaced *next;
	struct page *lost, *fresh;	/* with a reference of its own to `fresh` */
	u64 index;
};

static struct {
	struct protected *first;
	struct protected *making;	/* the one whose spares are being made, not in the list yet */
	struct protected *gone;		/* their spares still to be freed, with the lock not held */
	struct replaced *replaced;
	void *regions[MOST_REGIONS * 2];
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

/* Copies a page that may be broken. Linux is told of one that is, and comes to mend_page() with it a little later. */
static int read_page(struct page *into, struct page *from)
{
	if (PageHWPoison(from))
		return -EHWPOISON;
	if (harm == 3) {
		copy_highpage(into, from);
		return 0;
	}
	if (!copy_mc_highpage(into, from))
		return 0;
	unread++;
	return -EHWPOISON;
}

/* Whether copy_mc_highpage() is more than an ordinary copy here. Linux has it for x86 processors with this feature. */
static bool reads_safely(void)
{
#ifdef CONFIG_X86
	return IS_ENABLED(CONFIG_ARCH_HAS_COPY_MC) && boot_cpu_has(X86_FEATURE_ERMS);
#else
	return false;
#endif
}

static void turn_bit(struct page *page)
{
	u8 *address = kmap_local_page(page);

	address[PAGE_SIZE / 3] ^= 4;
	kunmap_local(address);
}

/* `page` is a copy. */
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
		if (page != virtax_zero_page())
			found = read_page(bounce, page);
		if (!found && page != virtax_zero_page()) {
			if (harm == 2 && sums != KEEP)
				turn_bit(bounce);
			found = take_in(it, index, bounce, to, sums);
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

/* virtax calls this under its lock when a layer is listed, before a machine uses it. */
void virtax_repair_listed(void *layer)
{
	struct replaced *it;
	struct xarray *store;
	u64 pages;

	if (!virtax_repair_steady(layer))
		return;
	merges++;
	store = virtax_repair_store(layer, &pages);
	for (it = table.replaced; it; it = it->next) {
		if (virtax_store_get(store, it->index) != it->lost)
			continue;
		get_page(it->fresh);
		if (xa_cmpxchg(store, it->index, it->lost, it->fresh, GFP_KERNEL) == it->lost)
			handed_over++;
		else
			put_page(it->fresh);
	}
}

void virtax_repair_gathered(void)
{
	if (merge_linger_ms)
		msleep(merge_linger_ms);
}

static bool merge_runs(void)
{
	void *layer = NULL;

	while ((layer = virtax_repair_layers(layer)))
		if (virtax_repair_merging(layer))
			return true;
	return false;
}

/* Under the lock: once no merge runs, none can still have a page that was replaced. */
static void forget_replaced(void)
{
	struct replaced *it;

	if (!table.replaced || merge_runs())
		return;
	while ((it = table.replaced)) {
		table.replaced = it->next;
		put_page(it->fresh);
		kfree(it);
	}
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
	forget_replaced();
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

	if (!error && !protect && hooked)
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

/* Under the lock, before the page is taken from the machines: every layer that has the very same page. */
static int holders_of(struct page *page, u64 index, void **holders)
{
	void *layer = NULL;
	int count = 0;
	u64 pages;

	while ((layer = virtax_repair_layers(layer))) {
		if (virtax_store_get(virtax_repair_store(layer, &pages), index) != page)
			continue;
		if (count == MOST_HOLDERS)
			return -E2BIG;
		holders[count++] = layer;
	}
	return count;
}

static int by_address(const void *a, const void *b)
{
	const void *one = *(void **)a, *other = *(void **)b;

	return one < other ? -1 : one > other;
}

/* The regions over these layers, each once, in the order in which their locks are taken. */
static int regions_over(void **holders, int layers_with_it)
{
	u32 count = 0, kept = 0, at;
	int which;

	for (which = 0; which < layers_with_it; which++) {
		u32 more = virtax_repair_regions(holders[which], table.regions + count);

		if (more > MOST_REGIONS || count + more > MOST_REGIONS)
			return -E2BIG;
		count += more;
	}
	sort(table.regions, count, sizeof(*table.regions), by_address, NULL);
	for (at = 0; at < count; at++)
		if (!kept || table.regions[kept - 1] != table.regions[at])
			table.regions[kept++] = table.regions[at];
	return kept;
}

/* With the page unmapped and every region's bucket held. */
static int rebuild(struct protected *it, u64 index, struct page *fresh, struct page *bounce)
{
	struct page *spare = it->spares[group_of(index)];
	int found;

	if (!spare)
		return -EIO;
	last_spare = page_to_pfn(spare);
	if (harm == 1)
		turn_bit(spare);
	found = xor_group(it, group_of(index), index, fresh, bounce, IGNORE);
	if (found >= 0)
		found = read_page(bounce, spare);
	if (found < 0)
		return found;
	xor_page(fresh, bounce);
	return sum_of(fresh) == it->sums[index] ? 0 : -EBADMSG;
}

/* Puts the new page into every layer that had the lost one. Each store's reference to that one is kept for ever, so that Linux
 * never hands it out again. No entry changes meanwhile: putting away, freeze and merge need the big lock for it. */
static int replace(void **holders, int count, struct page *lost, u64 index, struct page *fresh)
{
	int which, error = 0;
	u64 pages;

	for (which = 0; which < count; which++) {
		get_page(fresh);
		if (xa_cmpxchg(virtax_repair_store(holders[which], &pages), index, lost, fresh, GFP_KERNEL) != lost) {
			put_page(fresh);
			error = -EAGAIN;
		}
	}
	return error;
}

/* A page can fail again in the same merge, which may have gathered any of those before: all of them lead to the newest. */
static void remember(struct replaced *note, struct page *lost, u64 index, struct page *fresh)
{
	struct replaced *it;

	for (it = table.replaced; it; it = it->next) {
		if (it->fresh != lost)
			continue;
		get_page(fresh);
		it->fresh = fresh;
		put_page(lost);
		again++;
	}
	get_page(fresh);
	*note = (struct replaced){ .next = table.replaced, .lost = lost, .fresh = fresh, .index = index };
	table.replaced = note;
}

/* Under the lock: takes the page from every machine, rebuilds it and puts the new one in its place. */
static int repair(struct protected *it, struct page *lost, u64 index, struct page *fresh, struct page *bounce)
{
	void *holders[MOST_HOLDERS];
	int with_it = holders_of(lost, index, holders), count, at, error = 0;
	u32 bucket = virtax_repair_bucket(index);
	u64 began = ktime_get_ns(), locked;

	count = with_it < 0 ? with_it : regions_over(holders, with_it);
	if (count < 0)
		return count;
	for (at = 0; at < count; at++)
		virtax_bucket_lock(virtax_repair_buckets(table.regions[at]), bucket);
	locked = ktime_get_ns();
	wait_ns = locked - began;
	for (at = 0; at < count; at++)
		virtax_repair_zap(table.regions[at], index);
	zap_ns = ktime_get_ns() - locked;
	if (page_count(lost) != with_it)
		elsewhere++;
	if (mend)
		SetPageHWPoison(lost);	/* no group is rebuilt from it, and nobody is given it */
	/* A real failure takes the content before anybody can act. Here it goes once no machine can read it: one that
	 * read it earlier would have got the pattern, where a real chip raises an alarm. */
	if (spoil)
		memset_page(lost, 0, PATTERN, PAGE_SIZE);
	if (mend)
		error = rebuild(it, index, fresh, bounce);
	if (mend && !error)
		error = replace(holders, with_it, lost, index, fresh);
	shared += mend && !error && with_it > 1;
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
		spares_lost++;
		pr_err("virtax_host: a spare was lost and cannot be made anew (%d)\n", found);
		return -EIO;
	}
	atomic_inc(&alive);
	spares_mended++;
	return 0;
}

#ifndef VIRTAX_ATTACH		/* attached it is in attach.h */
bool virtax_records_lock(void)
{
	virtax_lock();
	return true;
}

void virtax_records_unlock(void)
{
	virtax_unlock();
}
#endif

/* Under the lock: whether the page is in any layer, with spares or without. */
static bool in_a_layer(struct page *page)
{
	void *layer = NULL, *entry;
	unsigned long index;
	u64 pages;

	while ((layer = virtax_repair_layers(layer)))
		xa_for_each(virtax_repair_store(layer, &pages), index, entry) {
			if (entry == page)
				return true;
			cond_resched();
		}
	return false;
}

/* Under the lock. A page that is being put away is in no layer any more: virtax keeps it until the disk has it. Its content went
 * into the file before that, so nothing is lost: once it is marked, who asks for it gets the file's copy (away.c, by add.py).
 * Linux need not hear of it. It would say that the failure was ignored, and that ends a process that had read the page. */
static bool leaves_for_the_file(struct page *page)
{
	if (!virtax_repair_kept(page))
		return false;
	SetPageHWPoison(page);		/* the kernel never hands it out again once virtax lets go of it */
	if (spoil)
		memset_page(page, 0, PATTERN, PAGE_SIZE);
	on_the_way++;
	return true;
}

/*
 * Pages that failed before the repair was there. Linux marked them and left them in their layers, and virtax's own code goes on
 * reading them. Code with the checks of add.py does not: a machine that asks for one ends. So whoever attaches looks first.
 */
u64 virtax_repair_failed_before(void)
{
	void *layer = NULL, *entry;
	unsigned long index;
	u64 found = 0, pages;

	while ((layer = virtax_repair_layers(layer)))
		xa_for_each(virtax_repair_store(layer, &pages), index, entry) {
			if (!xa_is_value(entry) && PageHWPoison(entry))
				found++;
			if (!(index % 1024))
				cond_resched();
		}
	return found;
}

static int failed_before_get(char *buffer, const struct kernel_param *param)
{
	u64 found, began;

	if (!virtax_records_lock())
		return -ENODEV;
	began = ktime_get_ns();
	found = virtax_repair_failed_before();
	began = ktime_get_ns() - began;
	virtax_records_unlock();
	return sysfs_emit(buffer, "%llu %llu\n", found, began / 1000);
}
static const struct kernel_param_ops failed_before_ops = { .get = failed_before_get };
module_param_cb(failed_before, &failed_before_ops, NULL, 0400);
MODULE_PARM_DESC(failed_before, "looks now: how many pages in all layers are marked as failed, and how many microseconds the lock was held for that");

/* All of them at one moment: read one by one, a failure may come between two. */
static int account_get(char *buffer, const struct kernel_param *param)
{
	int length;

	if (!virtax_records_lock())
		return -ENODEV;
	length = sysfs_emit(buffer, "failed=%lu mended=%lu pages_lost=%lu no_spare=%lu on_the_way=%lu spares_mended=%lu spares_lost=%lu not_ours=%lu unmended=%lu\n",
			    failed, mended, refused, no_spare, on_the_way, spares_mended, spares_lost, not_ours, unmended);
	virtax_records_unlock();
	return length;
}
static const struct kernel_param_ops account_ops = { .get = account_get };
module_param_cb(account, &account_ops, NULL, 0400);
MODULE_PARM_DESC(account, "what became of every failure, all at one moment");

/* A failed page, before Linux deals with it. 0 when it is rebuilt or not needed, -ENOENT when Linux must. */
static int mend_page(unsigned long pfn)
{
	struct page *lost = pfn_to_online_page(pfn), *fresh, *bounce;
	struct replaced *note;
	u64 began, found;
	struct protected *it;
	unsigned long index;
	int error = -ENOENT;

	if (!lost || lost == virtax_zero_page()) {
		virtax_lock();
		failed++;
		not_ours++;
		virtax_unlock();
		return -ENOENT;
	}
	fresh = virtax_page_new();
	bounce = alloc_page(GFP_KERNEL);
	note = kmalloc(sizeof(*note), GFP_KERNEL);
	virtax_lock();
	began = ktime_get_ns();
	failed++;
#ifdef VIRTAX_ATTACH
	/* The repair goes on or off at this moment, and code that does not look at the mark may read the page: it stays as it is. */
	if (!READ_ONCE(virtax_minds)) {
		if (in_a_layer(lost))
			no_spare++;
		else
			not_ours++;
		goto out;
	}
#endif
	it = find(lost, &index);
	if (!it) {
		error = mend_spare(lost, fresh, bounce);
		if (!error)
			fresh = NULL;
		if (error == -ENOENT && leaves_for_the_file(lost))
			error = 0;
		else if (error == -ENOENT && in_a_layer(lost))
			no_spare++;
		else if (error == -ENOENT)
			not_ours++;
		goto out;
	}
	found = ktime_get_ns();
	find_ns = found - began;
	last_layer = it->number;
	last_index = index;
	last_frame = last_spare = wait_ns = zap_ns = 0;
	error = fresh && bounce && note ? repair(it, lost, index, fresh, bounce) : -ENOMEM;
	mend_ns = ktime_get_ns() - found;
	if (error) {
		if (mend)
			SetPageHWPoison(lost);
		refused++;
		pr_err("virtax_host: page %#lx of a layer (frame %#lx) was lost and cannot be rebuilt (%d)\n", index, pfn, error);
		error = -EIO;
	} else if (mend) {
		mended++;
		last_frame = page_to_pfn(fresh);
		if (merge_runs()) {
			remember(note, lost, index, fresh);
			note = NULL;
		}
	} else {
		unmended++;
	}
out:
	virtax_unlock();
	kfree(note);
	if (fresh)
		put_page(fresh);	/* the layers have references of their own */
	if (bounce)
		__free_page(bounce);
	return error;
}

static int fail_set(const char *value, const struct kernel_param *param)
{
	unsigned long pfn;
	int error = kstrtoul(value, 0, &pfn);

	return error ? error : hooked ? mend_page(pfn) : -ENODEV;
}
static const struct kernel_param_ops fail_ops = { .set = fail_set };
module_param_cb(fail, &fail_ops, NULL, 0200);
MODULE_PARM_DESC(fail, "for the test: this page frame fails. Linux is not told when the page is not ours, where a real failure goes on to it");

/* A page that Linux has taken out of its own map gives the one who reads it in the kernel a fault, much as a broken one does,
 * and copy_mc_highpage() comes back from both in the same way. It is no machine check: no chip is broken. */
static int hide_set(const char *value, const struct kernel_param *param)
{
	unsigned long pfn;
	int error = kstrtoul(value, 0, &pfn);

	if (!error && !pfn_to_online_page(pfn))
		error = -ENXIO;
	return error ? error : param->arg ? clear_mce_nospec(pfn) : set_mce_nospec(pfn);
}
static const struct kernel_param_ops hide_ops = { .set = hide_set };
module_param_cb(hide, &hide_ops, NULL, 0200);
MODULE_PARM_DESC(hide, "for the test: Linux itself can no longer read this page frame");
module_param_cb(unhide, &hide_ops, (void *)1, 0200);
MODULE_PARM_DESC(unhide, "for the test: it can again");

/* How many calls of memory_failure() are in our code. */
static atomic_t answering = ATOMIC_INIT(0);

/* What a broken chip does to a page that has no spare: whoever reaches for it is ended by Linux (SIGBUS). A simulated failure
 * only marks the page, and virtax's machines would go on reading it, as the chip is well. */
static void make_unreadable(struct page *lost)
{
	void *layer = NULL, *entry, *holders[MOST_HOLDERS];
	int with_it, count, at;
	unsigned long index;
	u64 pages;

	virtax_lock();
	while ((layer = virtax_repair_layers(layer)))
		xa_for_each(virtax_repair_store(layer, &pages), index, entry)
			if (entry == lost)
				goto found;
	goto out;
found:
	with_it = holders_of(lost, index, holders);
	count = with_it < 0 ? with_it : regions_over(holders, with_it);
	if (count < 0) {
		pr_err("virtax_host: frame %#lx stays readable (%d)\n", page_to_pfn(lost), count);
		goto out;
	}
	for (at = 0; at < count; at++)
		virtax_bucket_lock(virtax_repair_buckets(table.regions[at]), virtax_repair_bucket(index));
	SetPageHWPoison(lost);
	for (at = 0; at < count; at++)
		virtax_repair_zap(table.regions[at], index);
	for (at = count; at-- > 0;)
		virtax_bucket_unlock(virtax_repair_buckets(table.regions[at]), virtax_repair_bucket(index));
out:
	virtax_unlock();
}

static int answer_failure(unsigned long pfn, int flags)
{
	int answer = mend_page(pfn);

	if (answer == -ENOENT) {
		answer = memory_failure(pfn, flags);
		if (unreadable && pfn_to_online_page(pfn))
			make_unreadable(pfn_to_online_page(pfn));
	}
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
int virtax_repair_start(void)
{
	int error;

	if (!reads_safely()) {
		pr_err("virtax_host: this processor cannot read a broken page without stopping the server, so no page is repaired\n");
		return -EOPNOTSUPP;
	}
	WRITE_ONCE(stopping, false);	/* it may have been switched off before */
	error = ftrace_set_filter_ip(&hook_ops, (unsigned long)memory_failure, 0, 0);
	if (!error)
		error = register_ftrace_function(&hook_ops);
	if (error) {
		pr_err("virtax_host: failures of memory are not heard of (%d), so no page is repaired\n", error);
		return error;
	}
	hooked = 1;
	if (!limit_mib)
		limit_mib = totalram_pages() >> (20 - PAGE_SHIFT) >> 4;
	queue_delayed_work(system_unbound_wq, &looking, 0);	/* what is there already waits for its spares now */
	return 0;
}

void virtax_repair_exit(void)
{
	WRITE_ONCE(stopping, true);
	if (hooked) {
		unregister_ftrace_function(&hook_ops);
		while (atomic_read(&answering))
			msleep(1);
		synchronize_rcu_tasks();	/* the last of them has left our code */
		hooked = 0;
	}
	cancel_delayed_work_sync(&looking);
	protect_none();
	virtax_lock();
	forget_replaced();
	virtax_unlock();
	flush_work(&freeing);
}

/* A merge that ran while the repair went off may have left some. */
void virtax_repair_forget(void)
{
	struct replaced *it;

	while ((it = table.replaced)) {
		table.replaced = it->next;
		put_page(it->fresh);
		kfree(it);
	}
	flush_work(&freeing);
}
