/* Between repair.c and virtax's own code for layers and regions, which bridge.c reaches. All of it under the module's lock. */
/* The first layer, or the one after `before`. */
void *virtax_repair_layers(void *before);
struct xarray *virtax_repair_store(void *layer, u64 *pages);
/* Whether the layer's pages never change again: no machine's own, all there, not read from a file bit by bit, not being merged. */
bool virtax_repair_steady(void *layer);
/* Whether a merge takes the layer's pages now. */
bool virtax_repair_merging(void *layer);
/* The regions over a layer, in the order in which their locks are taken. At most 256 are written down. */
u32 virtax_repair_regions(void *layer, void **into);
/* In how many machines' memory the layer lies. */
u32 virtax_repair_under(void *layer);
/* Keeps the layer and its pages, also once virtax let go of it. The last put frees it, so that one goes without the lock. */
void virtax_repair_hold(void *layer);
void virtax_repair_put(void *layer);
struct mutex *virtax_repair_buckets(void *region);
u32 virtax_repair_bucket(u64 index);
void virtax_repair_zap(void *region, u64 index);
/* Whether virtax keeps the page until the disk has it, as it is being put away. add.py puts this into away.c. */
bool virtax_repair_kept(struct page *page);

/* Called by virtax once it is loaded, when a layer comes into its list or leaves it, and before it is unloaded. */
int virtax_repair_start(void);
void virtax_repair_listed(void *layer);
void virtax_repair_gone(void *layer);
/* Called by a merge that has gathered its pages and not yet listed its layer, with no lock held. */
void virtax_repair_gathered(void);
void virtax_repair_exit(void);
/* When no merge can run any more. */
void virtax_repair_forget(void);

/* How many pages in all layers are marked as failed. With the module's lock held, and before virtax's own code is left. */
u64 virtax_repair_failed_before(void);
/* The module's lock, for who reads a number from outside. False, and not held, when virtax's records are not there: attached, virtax may have gone. */
bool virtax_records_lock(void);
void virtax_records_unlock(void);
