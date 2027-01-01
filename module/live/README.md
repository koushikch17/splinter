# Replacing the module's code while machines run

virtax's kernel module, `virtax_host`, looks after the memory of every machine on a server. Linux does not let it go while a machine runs. This folder is for replacing its code under running machines.

**Not built yet.** What exists is the small test in [`module/first`](../first). It replaces only the two outer functions that answer a memory fault. They keep no records. The logic behind them and all records stay where they were.

## How the small test works

| File in `module/first` | What |
|---|---|
| `shell.py` | Changes `c/fault.c` so that Linux reaches the two functions through a pointer, and adds `virtax_part_set`, which changes the pointer |
| `part/part.h` | What a part is: its owner and the two functions |
| `part/part.c` | One part. `a.c` and `b.c` make two modules of it, `virtax_part_a` and `virtax_part_b` |
| `test_swap.py` | Swaps the two 100 times while a machine checks its memory, copies start and points are taken |
| `common.py` | The machine that checks its own memory, and what the tests share |

A swap sets the pointer and waits with SRCU until no fault runs in the old part. Then the old part can be unloaded. Faults do not wait for a swap.

Result on three new servers: 300 of 300 swaps, and 162 of 162 copies started meanwhile had their memory right. A swap waited 49 to 75 microseconds for the old code at the median, and 6.2 milliseconds at most.

`build.sh` also adds the repair of failed pages (`mend.py`, `mend/`), which this test does not use.

## Run a test

On GitHub: write it into [`TESTS`](TESTS), one line for each test, and push to `live-update`. [`live.yml`](../../.github/workflows/live.yml) gives each test three new servers.

- A push that changes only `.md` files starts nothing. Neither does one whose last commit message holds `[skip ci]`.
- A new push stops the run before it.
- virtax's programs are built once and kept for as long as `virtax/` and `setup/build.sh` stay as they are. After a change there the build takes about 30 minutes.

```bash
gh run list --branch live-update
gh run view RUN                 # its jobs, with their numbers
gh api --allow-escape-sequences repos/koushikch17/splinter/actions/jobs/JOB/logs     # once the job has ended
```

On a server of your own, after `setup/build.sh` and `setup/install.sh`. **`load.sh` stops virtax and ends every machine on that server**, and a fault in the module can crash it. Use one you can spare, with Linux 6.17 or later:

```bash
module/first/build.sh ~/module     # builds the modules, loads nothing
module/first/load.sh ~/module      # puts the new virtax_host in place of the old one
proof/run.sh module/first/test_swap.py ~/module
```

`build.sh` copies the module's source from `/usr/src/virtax-host-0.1.28`, where virtax's installer puts it, and changes that copy. The Zig files are already turned into C there, in one file, `host.c`.

## Files of virtax's module

In [virtax](https://github.com/boxd-sh/virtax) at the commit in [`virtax/COMMIT`](../../virtax/COMMIT), folder `worker/kernel`. Our patches do not change it.

| File | What |
|---|---|
| `c/main.c` | Loading and unloading |
| `c/memory.c`, `c/control.c`, `c/storage.c` | The three devices, with the functions Linux calls |
| `c/fault.c` | The answer to a fault |
| `c/away.c` | Putting memory away, with a thread of its own, `virtax-away` |
| `c/inode.c`, `c/parallel.c` | The module's own file system, and work done in parallel |
| `zig/host.zig` | Start and end of the Zig part |
| `zig/Region.zig`, `zig/Layer.zig`, `zig/Memory.zig` | The records, each with a list of all in `all` |
| `zig/Away.zig`, `zig/names.zig` | More records that last: what is put away, and the counter for names |
| `tests/memory/` | virtax's own tests of the module |

The C files enter the Zig part through 22 functions, marked `export fn` in `zig/`.
