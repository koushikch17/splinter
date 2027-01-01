/* Between repair.c and virtax's own code for layers and regions, which bridge.c reaches. All of it under the module's lock. */
/* The first layer, or the one after `before`. */
void *virtax_repair_layers(void *before);
struct xarray *virtax_repair_store(void *layer, u64 *pages);
/* Whether the layer's pages never change again: no machine's own, all there, not read from a file bit by bit, not being merged. */
bool virtax_repair_steady(void *layer);
/* The regions over a layer, in the order in which their locks are taken. At most 256 are written down. */
u32 virtax_repair_regions(void *layer, void **into);
struct mutex *virtax_repair_buckets(void *region);
u32 virtax_repair_bucket(u64 index);
void virtax_repair_zap(void *region, u64 index);

/* Called by virtax when a layer leaves its list, and when the module is unloaded. */
void virtax_repair_gone(void *layer);
void virtax_repair_exit(void);

/* Called for a failed page before Linux deals with it. 0 when it is rebuilt, -ENOENT when it is in no layer with spares. */
int virtax_mend(unsigned long pfn);
