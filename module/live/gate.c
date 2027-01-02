/*
 * The gate's own look at the records. split.py puts it behind host.c in the
 * shell and defines the names in capitals, because Zig puts a number behind
 * each name. It uses none of the brain's code for the question it answers:
 * is this the page the machine must see here?
 *
 * It is called for a fault just before its page is mapped, with the page's
 * bucket locked: that is the first thing it makes sure of. So the marks are
 * as the brain left them, and the layers are neither freed nor put away.
 *
 * A point or a merge gives the region a new chain of layers, and then waits
 * for every bucket before it frees the old one. So while a fault has its
 * bucket the chain changes once at most, and the brain used the one that was
 * there when the bucket was locked or the one that is there now. The gate
 * knows both, and needs neither to wait for the point nor to guess.
 */
const char virtax_gate_unsure[] = "cannot tell";
bool virtax_gate_same(void *page, void *other);
bool virtax_gate_blind(void *page);

static const char put_away[] = "a page from below one that it did not bring back";

static bool marked(const uint64_t *words, uint64_t index)
{
	return __atomic_load_n(&words[index / 64], __ATOMIC_RELAXED) >> (index % 64) & 1;
}

/* `wrong` when the two differ. A failed page that is not minded yet is not read, so for that one nobody can tell. */
static const char *unlike(void *page, void *expected, const char *wrong)
{
	if (page == expected)
		return NULL;
	if (virtax_gate_blind(page) || virtax_gate_blind(expected))
		return virtax_gate_unsure;
	return virtax_gate_same(page, expected) ? NULL : wrong;
}

static struct REGION *region_at(void *memory, uint64_t offset, uint64_t *index)
{
	struct REGION *region = __atomic_load_n(&((struct MEMORY *)memory)->regions, __ATOMIC_ACQUIRE);

	for (; region; region = __atomic_load_n(&region->sibling, __ATOMIC_ACQUIRE)) {
		*index = offset - region->at / 4096;
		if (offset >= region->at / 4096 && *index < region->pages)
			break;
	}
	return region;
}

/* The page that the lowest `level` layers show: `level` becomes the one that has it. NULL: none has. `away`: one has it, but not in memory. */
static void *page_of(struct CHAIN *chain, uint64_t index, uint32_t *level, bool *away)
{
	*away = false;
	for (; *level > 0; --*level) {
		struct LAYER *layer = chain->layers.array[*level - 1];
		uint64_t entry = 0;
		void *page;

		if (index >= layer->pages)
			continue;
		page = virtax_store_look(layer->store, index, &entry);
		if (page)
			return page;
		*away = entry & 0xffffffff || (layer->origin == 0 && !virtax_store_absent(layer->store, index));
		if (*away)
			return NULL;
	}
	return NULL;
}

/* A chain that the fault may have used, and what its top layer had there when the bucket was locked. */
struct view {
	struct CHAIN *chain;
	int own;
};

static void *top_of(const struct view *view)
{
	return view->chain->layers.array[view->chain->depth - 1]->store;
}

/* The chain that is there now and, when it is another, the one from `before`. Says how many. */
static int views_of(struct REGION *region, void *before, int own, struct view views[2])
{
	views[0] = (struct view){ __atomic_load_n(&region->chain, __ATOMIC_ACQUIRE), own };
	if (views[0].chain == before)
		return 1;
	views[1] = (struct view){ before, own };
	if (top_of(&views[0]) != top_of(&views[1]) && own > 0)		/* a point: the new top was empty, and what the machine had is below it */
		views[0].own = 0;
	return 2;
}

/* Whether the machine has no memory there, so that an error is the right answer. */
bool virtax_gate_nowhere(void *memory, uint64_t offset)
{
	uint64_t index;

	return !region_at(memory, offset, &index);
}

/*
 * A fault has just locked a bucket. If it is the one of its page, this says
 * what the machine's own layer has there before the brain changes anything:
 * 0 nothing, 1 zeros, 2 a page. -1: it is another bucket. `before` becomes
 * the chain that is there now. It stays as long as the bucket is locked.
 */
int virtax_gate_before(void *memory, uint64_t offset, void *table, uint32_t bucket, void **before)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct CHAIN *chain;
	uint32_t level;
	void *page;
	bool away;

	if (!region || region->table != table || BUCKET(index) != bucket)
		return -1;
	chain = __atomic_load_n(&region->chain, __ATOMIC_ACQUIRE);
	*before = chain;
	level = chain->depth;
	page = page_of(chain, index, &level, &away);
	if (level != chain->depth)
		return 0;
	return page == virtax_zero_page() ? 1 : 2;
}

/*
 * What the machine must see there, whatever the brain has put in the top
 * layer since. NULL: a layer has it, but not in memory.
 */
static void *seen(const struct view *view, uint64_t index, uint32_t *level)
{
	void *page;
	bool away;

	*level = view->own == 1 ? 0 : view->own == 0 ? view->chain->depth - 1 : view->chain->depth;
	page = page_of(view->chain, index, level, &away);
	return page ? page : away ? NULL : virtax_zero_page();
}

/* Whether the page that the machine must see there has failed and could not be rebuilt. */
bool virtax_gate_failed(void *page);
bool virtax_gate_lost(void *memory, uint64_t offset, int own, void *before)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct view views[2];
	uint32_t level;
	void *page;
	int at;

	if (!region || !before)
		return false;
	for (at = views_of(region, before, own, views) - 1; at >= 0; at--) {
		page = seen(&views[at], index, &level);
		if (page && virtax_gate_failed(page))
			return true;
	}
	return false;
}

static const char no_zeros[] = "nothing where the machine has zeros: it would see what lies below";
static const char wrong_copy[] = "a new page in the machine's layer with other bytes than the machine had there";

static const char *judge_write(const struct view *view, uint64_t index, void *page)
{
	uint32_t level;
	void *expected;

	if (virtax_store_get(top_of(view), index) != page)
		return "a page that is not the machine's own, open for writing";
	if (view->own != 0 && view->own != 1)
		return NULL;
	expected = seen(view, index, &level);
	if (!expected)
		return put_away;
	if (page == expected)
		return "a page of a layer below, open for writing";
	return unlike(page, expected, wrong_copy);
}

static const char *judge_read(const struct view *view, struct REGION *region, uint64_t index, void *page)
{
	uint32_t level;
	void *expected = seen(view, index, &level);
	const char *why;

	if (!expected)
		return put_away;
	why = unlike(page, expected, "a page with other bytes than the machine has there");
	if (why)
		return why;
	if (view->own != 1 && level != view->chain->depth && !marked(region->below, index))
		return "a page of a layer below without its mark: it would stay in sight after the machine writes there";
	return NULL;
}

/*
 * NULL: the page is right. virtax_gate_unsure: it cannot tell. Anything else
 * says what is wrong. `own` and `before` are what virtax_gate_before said,
 * with -1 for `own` when it was asked about another page.
 */
const char *virtax_gate_judge(void *memory, uint64_t offset, void *page, bool write, void *table, uint32_t bucket, int own, void *before)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct view views[2];
	const char *why;
	int count;

	if (!region)
		return "a page where the machine has no memory";
	if (region->table != table || BUCKET(index) != bucket)
		return "a page without its lock";
	count = views_of(region, before, own, views);

	if (write) {
		if (page == virtax_zero_page())
			return "the page of zeros that all machines share, open for writing";
		/* The brain used the chain that has the page on top. Were both asked, a page put into the new one by mistake would pass for one of the old. */
		why = judge_write(&views[count == 2 && virtax_store_get(top_of(&views[0]), index) != page], index, page);
		if (why && why != virtax_gate_unsure)
			return why;
		if (!marked(region->written, index) || !marked(region->writable, index))
			return "a page open for writing without its marks: the next point would miss what is written";
		return why;
	}

	why = judge_read(&views[0], region, index, page);
	if (why && count == 2) {
		const char *other = judge_read(&views[1], region, index, page);

		if (!other || other == virtax_gate_unsure)
			return other;
	}
	return why;
}

/* A fault is about to let its page's lock go. Whether it leaves a wrong page behind that it did not map. `passed` is the one it did. */
const char *virtax_gate_after(void *memory, uint64_t offset, int own, void *before, void *passed)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct view views[2];
	uint32_t level;
	void *page, *expected;
	int at;

	if (!region)
		return NULL;
	for (at = views_of(region, before, own, views) - 1; at >= 0; at--) {
		if (views[at].own != 0 && views[at].own != 1)
			continue;
		page = virtax_store_get(top_of(&views[at]), index);
		if (!page && views[at].own)
			return no_zeros;
		if (!page || page == passed)
			continue;
		expected = seen(&views[at], index, &level);
		if (expected && unlike(page, expected, wrong_copy) == wrong_copy)
			return wrong_copy;
	}
	return NULL;
}

/* A fault was refused. The machine's own layer gets back what it had there before it: nothing, or zeros. */
void virtax_gate_undo(void *memory, uint64_t offset, int own, void *before)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct view views[2];
	void *store, *page;
	int at;

	if (!region)
		return;
	for (at = views_of(region, before, own, views) - 1; at >= 0; at--) {
		store = top_of(&views[at]);
		page = virtax_store_get(store, index);
		if (views[at].own == 1 && page != virtax_zero_page())
			virtax_store_set(store, index, virtax_zero_page());
		else if (views[at].own == 0 && page)
			virtax_store_drop(store, index, page);
	}
}
