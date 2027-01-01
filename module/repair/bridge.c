/*
 * Appended to zig.c by add.py: what repair.c asks of virtax's own code, which is static there. repair.h says what each does.
 * The names in capitals are defined by add.py, because Zig puts a number behind each name.
 */
void *virtax_repair_layers(void *before)
{
	return before ? ((struct LAYER *)before)->next : ALL_LAYERS;
}

void *virtax_repair_store(void *layer, uint64_t *pages)
{
	*pages = ((struct LAYER *)layer)->pages;
	return ((struct LAYER *)layer)->store;
}

bool virtax_repair_steady(void *layer)
{
	struct LAYER *it = layer;

	return it->is != 2 && it->origin != 0 && it->whole && !it->filling && !it->merging;
}

bool virtax_repair_merging(void *layer)
{
	return ((struct LAYER *)layer)->merging != 0;
}

uint32_t virtax_repair_regions(void *layer, void **into)
{
	return SHARING(layer, (struct REGIONS *)into);
}

uint32_t virtax_repair_under(void *layer)
{
	return ((struct LAYER *)layer)->under;
}

void virtax_repair_hold(void *layer)
{
	HOLD(layer);
}

void virtax_repair_put(void *layer)
{
	PUT(layer);
}

void *virtax_repair_buckets(void *region)
{
	return ((struct REGION *)region)->table;
}

uint32_t virtax_repair_bucket(uint64_t index)
{
	return BUCKET(index);
}

void virtax_repair_zap(void *region, uint64_t index)
{
	ZAP(region, index, 1);
}
