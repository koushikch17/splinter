/*
 * Appended to zig.c by mend.py: what mend.c asks of virtax's own code, which is static there.
 * The names in capitals are defined by mend.py, because Zig puts a number behind each name.
 */
void *virtax_mend_layers(void *before);
void *virtax_mend_store(void *layer, uint64_t *pages);
bool virtax_mend_steady(void *layer);
uint32_t virtax_mend_regions(void *layer, void **into);
void *virtax_mend_table(void *region);
void virtax_mend_zap(void *region, uint64_t index);
uint32_t virtax_mend_bucket(uint64_t index);

/* The first layer, or the one after `before`. */
void *virtax_mend_layers(void *before)
{
	return before ? ((struct LAYER *)before)->next : ALL_LAYERS;
}

void *virtax_mend_store(void *layer, uint64_t *pages)
{
	*pages = ((struct LAYER *)layer)->pages;
	return ((struct LAYER *)layer)->store;
}

/* Whether the layer's pages never change again: no machine's own, all there, not read from a file bit by bit, not being merged. */
bool virtax_mend_steady(void *layer)
{
	struct LAYER *it = layer;

	return it->is != 2 && it->origin != 0 && it->whole && !it->filling && !it->merging;
}

/* The regions over a layer, in the order in which their locks are taken. At most 256 are written down. */
uint32_t virtax_mend_regions(void *layer, void **into)
{
	return SHARING(layer, (struct REGIONS *)into);
}

void *virtax_mend_table(void *region)
{
	return ((struct REGION *)region)->table;
}

void virtax_mend_zap(void *region, uint64_t index)
{
	ZAP(region, index, 1);
}

uint32_t virtax_mend_bucket(uint64_t index)
{
	return BUCKET(index);
}
