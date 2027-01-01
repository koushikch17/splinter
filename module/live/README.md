# Replacing the module's code while machines run

virtax's kernel module, `virtax_host`, looks after the memory of every machine on a server. Linux does not let it go while a machine runs. This folder replaces its code under running machines, and brings the old code back when the new code is not good.

## How it works

The module is split in two.

- **The shell** stays. It holds everything Linux has a pointer to, and every record that must last.
- **The brain** is the rest: virtax's Zig, and the C around it. One is built into the shell. Others are modules of their own. They do nothing when they are loaded, until they are ordered.

`split.py` makes both from the source that virtax's installer puts on the server. Nothing in virtax itself changes.

A swap goes like this:

1. A brain is loaded. The shell compares its records with its own: every field's place, size and type, as the compiler made them. If one differs, it refuses the brain and says which.
2. On the order, new calls go to the new brain at once. Calls that are inside the old one finish there. Both work on the same records under the same locks, so nothing is copied and no machine is paused.
3. The shell waits with SRCU until the old brain is empty. A call that waits for free memory is told to leave, and goes on in the new brain.
4. If that takes longer than `limit_ms`, the old brain comes back.
5. With `trial_ms` set, the new brain is on trial: the old one comes back unless somebody confirms in time.

| File in `/sys/module/virtax_host/parameters` | What |
|---|---|
| `brain` | The current brain. Write the name of a loaded one, or `built-in`, to swap to it |
| `state` | `idle`, `draining`, `trial` or `undoing` |
| `last` | How the last swap ended: `none`, `done`, `limit`, `undone` or `expired` |
| `limit_ms`, `trial_ms` | The time limit (10000), and the time on trial (0: no trial) |
| `confirm`, `undo` | Write 1 |
| `swaps`, `undos`, `refused`, `drain_us` | Counts, and how long the last swap waited at most |
| `calls` | How often each brain was called, by way in |

## What it cannot do

- It replaces code, not records. A brain that needs other records is refused.
- The compiler knows where a field is, not what it means. Whoever changes a meaning, the order of the locks or the states of a page must change `VIRTAX_RULES` in `layout.h` by hand.
- Undo brings the old code back. It does not take back what the new code wrote.
- After the time limit the old brain is back at once, but the swap is only over when the call that was stuck has ended. No other swap can start before.
- The shell itself can only be replaced as before, with no machine running.
- virtax's 29 tests that need its test hooks do not run with a loaded brain.

## Files

| File | What |
|---|---|
| `split.py` | Makes the shell, or a brain, from virtax's source. It stops if the source is not what it expects |
| `shell.c`, `shell.h` | The shell and the switch |
| `brain.c`, `layout.h` | What a brain offers, and the form of its table of records |
| `build.sh`, `load.sh` | Build the shell and two brains, and put the shell in place of virtax's module |
| `swap.py` | Orders a swap and waits for its end |
| `test_swap.py` | Swaps while a machine checks its memory, copies start, points are taken, layers merge and memory is put away on the disk |
| `hold.py` | Holds one call inside a brain: a swap must wait for it, give up at the limit, and undo |
| `test_refuse.py` | Brains that do not fit, and brains that are in use |
| `virtax_tests.sh` | `hold.py`, then virtax's own tests of its module beside swaps without a break |

The two brains of the tests are the same code under two names. What is tested is the swap.

## Related work

Replacing a kernel module that looks after the memory of machines is not new. [Vmem](https://arxiv.org/abs/2511.09961) of Alibaba Cloud and [Taiji](https://arxiv.org/abs/2511.09936) both split such a module into a part that stays and a part that is replaced, and both are in use on many servers. Linux can also replace single functions with its own live patches. This is our own code for virtax's module. It took nothing from theirs.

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
module/live/build.sh ~/module      # builds the modules, loads nothing
module/live/load.sh ~/module       # puts the new virtax_host in place of the old one
proof/run.sh module/live/test_swap.py ~/module
```

The small test that came first is in [`module/first`](../first). It replaced only the two functions that answer a memory fault.
