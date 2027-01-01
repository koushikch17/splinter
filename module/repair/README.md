# Repairing failed memory under running machines

Machines started from one point share pages of memory. When such a page fails, every machine that uses it is hit. This folder is for rebuilding the page and putting it back while the machines run.

**Being built.** What works: pages of every layer that machines share are rebuilt. The spares come and go by themselves:

- Once a second the module looks for layers that machines use and that have no spares yet, and makes them in the background. Until then, for about a second, a new layer is not protected.
- When virtax lets go of a layer, its spares go too.
- All spares together take at most a sixteenth of the server's memory. `limit_mib` changes that.
- Every page has a checksum (CRC-32C, 4 bytes). A rebuilt page that does not match is not used: the page is refused and stays lost.
- A lost page is mapped, copied and handed out to nobody. A machine that asks for it ends. It never reads something wrong, and the others run on.
- A spare that fails is made anew.
- A merge takes the very pages of its layers into a new one. A page that fails while it does so is replaced there too, before a machine uses the new layer.
- Refused: a page that lies under more than 256 machines, and a second lost page of one group of 16.
- What it does is in `/sys/module/virtax_host/parameters`: `layers`, `waiting` (layers without spares), `mended`, `refused` and others. `modinfo -p virtax_host.ko` explains them. `protect` switches it off and on.

| File | What |
|---|---|
| `repair.c`, `repair.h` | The spares, in a table of their own, and the repair |
| `bridge.c`, `add.py` | Connect it with virtax's own code for layers and regions |
| `build.sh`, `load.sh` | Build the module, and put it in place of virtax's |
| `test_layers.py` | Seven machines share three layers unequally. Pages of each fail, and are compared in every machine |
| `test_refuses.py` | Damages what a page is rebuilt from, and sees that no wrong page is used and no lost one read |
| `test_moments.py` | Pages fail without a pause while points are taken, machines start and go, layers are merged, and memory is put away to a file |
| `test_by_itself.py` | Starts and removes machines many times, also while spares are made, and looks for spares left behind |

## The small test this grew out of

| File in `module/first` | What |
|---|---|
| `mend/mend.c` | Keeps one spare page, the XOR, for every 16 pages of a layer, and rebuilds a failed page from the others |
| `mend/bridge.c`, `mend.py` | Connect it with virtax's own code for layers and regions |
| `catch/virtax_catch.c` | Hears of a failed page before Linux acts on it |
| `test_repair.py` | Lets shared pages fail under five machines, and compares what they have afterwards |
| `test_catch.py` | Tests the catching alone |
| `common.py` | The machine that checks its own memory, and what the tests share |

The failures are simulated: Linux is told that a page failed. Before the repair the page is overwritten with a pattern, so a repair that used the old page would be seen.

Result on three new servers: 897 of 897 failed pages were rebuilt and compared in five running machines. A repair took about 0.1 milliseconds and finding the page about 1. The spares take 6.3 % more memory.

Not covered by the small test:

- More than one layer at a time.
- Pages that a machine wrote itself.
- Two lost pages of one group. The repair refuses the second and says so.
- Freeze, merge and eviction at the same moment as a repair.
- Linux itself reading the failed page.

## Run a test

On GitHub: write it into [`TESTS`](TESTS), one line for each test, and push to `memory-repair`. [`repair.yml`](../../.github/workflows/repair.yml) gives each test three new servers.

- A push that changes only `.md` files starts nothing. Neither does one whose last commit message holds `[skip ci]`.
- A new push stops the run before it.
- virtax's programs are built once and kept for as long as `virtax/` and `setup/build.sh` stay as they are. After a change there the build takes about 30 minutes.

```bash
gh run list --branch memory-repair
gh run view RUN                 # its jobs, with their numbers
gh api --allow-escape-sequences repos/koushikch17/splinter/actions/jobs/JOB/logs     # once the job has ended
```

On a server of your own, after `setup/build.sh` and `setup/install.sh`. **`load.sh` stops virtax and ends every machine on that server**, and a fault in the module can crash it. Use one you can spare, with Linux 6.17 or later:

```bash
module/repair/build.sh ~/module    # builds the modules, loads nothing
module/repair/load.sh ~/module     # puts the new virtax_host in place of the old one
proof/run.sh module/repair/test_layers.py ~/module
```

`build.sh` copies the module's source from `/usr/src/virtax-host-0.1.28`, where virtax's installer puts it, and changes that copy. The Zig files are already turned into C there, in one file, `host.c`.

## Files of virtax's module

In [virtax](https://github.com/boxd-sh/virtax) at the commit in [`virtax/COMMIT`](../../virtax/COMMIT), folder `worker/kernel`. Our patches do not change it.

| File | What |
|---|---|
| `c/store.c`, `c/page.c` | The pages of a layer |
| `c/fault.c`, `zig/fault.zig` | The answer to a fault |
| `zig/Layer.zig`, `zig/Region.zig` | Layers, and the memory of a machine as a chain of them |
| `zig/freeze.zig`, `zig/merge.zig`, `zig/Away.zig` | What else moves pages: freeze, merge and eviction |
| `tests/memory/` | virtax's own tests of the module |
