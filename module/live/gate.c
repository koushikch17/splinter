/*
 * The gate's own look at the records. split.py puts it behind host.c in the
 * shell and defines the names in capitals, because Zig puts a number behind
 * each name. It uses none of the brain's code for the question it answers:
 * is this the page the machine must see here?
 *
 * It is called for a fault just before its page is mapped, with the page's
 * bucket locked: that is the first thing it makes sure of. So the marks are
 * as the brain left them, and the layers are neither freed nor put away.
 */
const char virtax_gate_unsure[] = "cannot tell";
bool virtax_gate_same(void *page, void *other);

static const char put_away[] = "a page from below one that it did not bring back";

static bool marked(const uint64_t *words, uint64_t index)
{
	return __atomic_load_n(&words[index / 64], __ATOMIC_RELAXED) >> (index % 64) & 1;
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

/* Whether the machine has no memory there, so that an error is the right answer. */
bool virtax_gate_nowhere(void *memory, uint64_t offset)
{
	uint64_t index;

	return !region_at(memory, offset, &index);
}

/*
 * A fault has just locked a bucket. If it is the one of its page, this says
 * what the machine's own layer has there before the brain changes anything:
 * 0 nothing, 1 zeros, 2 a page. -1: it is another bucket.
 */
int virtax_gate_before(void *memory, uint64_t offset, void *table, uint32_t bucket)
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
	level = chain->depth;
	page = page_of(chain, index, &level, &away);
	if (level != chain->depth)
		return 0;
	return page == virtax_zero_page() ? 1 : 2;
}

/*
 * NULL: the page is right. virtax_gate_unsure: a freeze is under way and this
 * look cannot tell. Anything else says what is wrong. `own` is what
 * virtax_gate_before said, or -1. `right` is set when the brain filled a new
 * page with the wrong bytes: nobody has seen it yet, and these are the right ones.
 */
const char *virtax_gate_judge(void *memory, uint64_t offset, void *page, bool write, void *table, uint32_t bucket, int own, void **right)
{
	uint64_t index;
	struct REGION *region = region_at(memory, offset, &index);
	struct CHAIN *chain;
	uint32_t level;
	void *expected;
	bool away;

	if (!region)
		return "a page where the machine has no memory";
	if (region->table != table || BUCKET(index) != bucket)
		return "a page without its lock";
	chain = __atomic_load_n(&region->chain, __ATOMIC_ACQUIRE);

	if (write) {
		if (page == virtax_zero_page())
			return "the page of zeros that all machines share, open for writing";
		if (virtax_store_get(chain->layers.array[chain->depth - 1]->store, index) != page)
			/* During a freeze the fault may have begun before it, when the layer now under the top was the machine's own. */
			return __atomic_load_n(&region->freezing, __ATOMIC_ACQUIRE) ? virtax_gate_unsure :
			       "a page that is not the machine's own, open for writing";
		if (own == 0 || own == 1) {
			/* This fault made the page. Until it is mapped it must hold what the machine saw there before. */
			level = own ? 0 : chain->depth - 1;
			expected = page_of(chain, index, &level, &away);
			if (away)
				return put_away;
			if (!expected)
				expected = virtax_zero_page();
			if (!virtax_gate_same(page, expected)) {
				*right = expected;
				return "a new page for writing with other bytes than the machine had there";
			}
		}
		if (!marked(region->written, index) || !marked(region->writable, index))
			return "a page open for writing without its marks: the next point would miss what is written";
		return NULL;
	}

	level = chain->depth;
	expected = page_of(chain, index, &level, &away);
	if (!expected)
		expected = virtax_zero_page();
	if (page != expected && (away || !virtax_gate_same(page, expected))) {
		if (__atomic_load_n(&region->freezing, __ATOMIC_ACQUIRE) || __atomic_load_n(&region->chain, __ATOMIC_ACQUIRE) != chain)
			return virtax_gate_unsure;
		return away ? put_away : "a page with other bytes than the machine has there";
	}
	if (level != chain->depth && !marked(region->below, index))
		return __atomic_load_n(&region->freezing, __ATOMIC_ACQUIRE) ? virtax_gate_unsure :
		       "a page of a layer below without its mark: it would stay in sight after the machine writes there";
	return NULL;
}
