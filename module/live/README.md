# Replacing the module's code while machines run

virtax's kernel module, `virtax_host`, looks after the memory of every machine on a server. Linux does not let it go while a machine runs. This folder replaces its code under running machines, watches each page that the new code hands out, and brings the old code back by itself when one is wrong.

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

### The gate

New code may be wrong in ways that no comparison of records shows. So on trial it is not trusted.

Only the shell can map a page for a machine. For each fault that a brain on trial answers, the shell looks at the page's lock, at what the machine had there before the brain did anything, and at the page that the brain wants to map. It walks the layers with code of its own (`gate.c`). A page is refused when it

- has other bytes than the machine has there, or leaves out a layer whose page is on the disk,
- is open for writing and is not the machine's own, or is the page of zeros that all share,
- is open for writing without its marks, so that the next point would miss what is written,
- comes from a layer below without its mark, so that it would stay in sight after a write,
- is given without its lock, or where the machine has no memory,
- or takes away zeros that the machine has, so that it would see what lies below.

An error for an answer counts as wrong too, also "out of memory", unless the machine really has no memory there. So does a wrong new page that is left behind and not mapped.

A page that is found wrong is not mapped. The shell puts the page in the machine's own layer back as it was before the fault, the old brain returns, and the machine's next try goes there. The machine sees a slow memory access. The one exception is under [What it cannot do](#what-it-cannot-do): while a point is taken, the gate sometimes cannot tell.

### One machine first

With `first` set to the process of a machine's monitor, a new brain gets the faults of that machine only. Everything else stays with the old brain, and both work on the same records at the same time. Write 1 to `all` and every machine follows, still on trial. If the first machine ends, the old brain stays.

| File in `/sys/module/virtax_host/parameters` | What |
|---|---|
| `brain` | The current brain. Write the name of a loaded one, or `built-in`, to swap to it |
| `state` | `idle`, `first`, `draining`, `trial` or `undoing` |
| `last` | How the last swap ended: `none`, `done`, `limit`, `undone`, `expired`, `wrong`, or `gone` with the first machine |
| `limit_ms`, `trial_ms` | The time limit (10000), and the time on trial (0: no trial) |
| `first`, `all` | One machine first: the process of its monitor, then write 1 |
| `confirm`, `undo` | Write 1 |
| `wrong` | The last wrong thing the gate saw |
| `check_trial`, `check_always` | The gate on trial (Y), and also without a trial (N): then it only counts |
| `pages_checked`, `pages_unsure`, `pages_wrong` | What the gate counted |
| `swaps`, `undos`, `refused`, `drain_us` | Counts, and how long the last swap waited at most |
| `calls` | How often each brain was called, by way in |

## A whole update in one command

```bash
sudo python3 module/live/update.py ~/module /usr/src/virtax-host-NEW
```

It builds the new code, loads it, gives it to one machine, then to all, and keeps it. On each of the two trials the gate must have looked at enough pages (`--pages`, 20) for long enough (`--seconds`, 20), and found none wrong. Otherwise the old code comes back. So it does when the command is stopped. If the command is killed, the module brings the old code back by itself when its time is over.

`test_update.py` passed on [6 of 6 servers](https://github.com/koushikch17/splinter/actions/runs/53179585252) (commit `e3780f0`). Under a machine in use, with copies starting and points being taken, the command

- changed nothing for code that does not build, and for code whose records differ,
- took back code with a planted fault after 0.3 s at most, and only one machine had ever had it,
- went back when it saw too little, when it was stopped, and when it was killed,
- brought all machines to the code of virtax 0.1.27, then to 0.1.28 and then to 0.1.30, in about a minute each with the build.

The module's code is the same in 0.1.28, 0.1.29 and 0.1.30. Only its version number differs.

Nothing else here needs this command.

## Results

All numbers are from new GitHub servers, six for each test. `test_fix.py` ran in [53151530064](https://github.com/koushikch17/splinter/actions/runs/53151530064), commit `1884fa8`. The others ran in [53148405955](https://github.com/koushikch17/splinter/actions/runs/53148405955), commit `928a37b`. Between the two only `test_fix.py` and the list of tests changed.

| Test | Servers that passed | What was seen |
|---|---|---|
| `test_swap.py` | 6 of 6 | 1,001 swaps on each server, 6,006 in all, and each ended well. Meanwhile a machine checked its memory, 386 copies started, points were taken, layers merged and memory went to the disk. No wrong byte. The same machine in the same process |
| `test_trial.py` | 6 of 6 | 15 of 15 planted faults were stopped. 14 of them did harm without the gate; the last is a race that no test can order |
| `test_fix.py` | 6 of 6 | Under a real machine all 13 faults tried were found within 0.44 s. Good code on trial was not blamed while memory was short. The machine went from the code of virtax 0.1.27 to 0.1.28. One machine first worked |
| `test_refuse.py` | 6 of 6 | Brains whose records differ are refused, and say where |
| `virtax_tests.sh` | 2 of 6 | virtax's own 106 tests beside 44,492 swaps. On four servers one of the 106 failed. They fail without our code too, see below |

**The real fix.** In virtax 0.1.27, an order to keep no memory at all makes every machine on the server wait for room that never comes. 0.1.28 refuses such an order. The test brings a running machine to the old code, shows that it stands still, lets it go, and brings it to the new code. Then the same order is refused and the machine runs on.

**False alarms.** With the gate looking at every page and only right brains at work, it looked at 701 million pages and called none wrong. For 0.3 % of them it could not tell.

**What a swap costs.** New calls go to the new brain at once. The old brain was empty after 7 to 27 ms at the median, and after 2.8 s at most. No machine is stopped for that time.

**What the split costs.** Memory faults are answered at 96 to 99 % of the speed of virtax's own module. With every page looked at, as on trial, it is 67 to 76 %. It is virtax's own measure, in turn on the same server.

**The tests that failed.** Two of virtax's 106 tests depend on the server they run on.

- `removal::nothing_is_left_once_everything_is_removed` failed on three servers. It compares the free memory of the whole server before and after, and allows 256 MiB. Just before that it asks the module what it holds, and the answer was nothing each time.
- `giving_up::giving_up_a_large_layer_holds_up_no_other_machines_work_in_the_module` failed on one. It needs a server that is slow enough to measure.

We ran the same 106 tests on virtax's own module too, with none of our code and no swap. [There](https://github.com/koushikch17/splinter/actions/runs/53139523726) one test failed on 3 of 6 servers: the first on two of them, and one of the same kind as the second on the third. Free memory went down by up to 499 MiB there, and by up to 521 MiB with our code. So we take both for noise of the servers. In two earlier runs with our code, 5 and 4 of 6 servers passed.

## What it cannot do

- It replaces code, not records. A brain that needs other records is refused.
- The compiler knows where a field is, not what it means. Whoever changes a meaning, the order of the locks or the states of a page must change `VIRTAX_RULES` in `layout.h` by hand.
- The gate looks at faults. It does not see what a brain does in an order, a merge or while it puts memory away, and it cannot know whether bytes that come back from the disk are right.
- While a point is taken the gate sometimes cannot tell. It counts such a page as unsure and lets it pass.
- Undo brings the old code back. It takes back the page that was refused, and nothing else that the new code wrote. Marks that say "this page was written" may stay: then the next point saves a page too many.
- "One machine first" is about faults. To make room, the new brain may put away pages of other machines too.
- If the server really runs out of memory during a trial, the new brain is blamed for it and the old one comes back.
- A trial only shows what machines do meanwhile. New code that is wrong in a way nobody meets before you confirm is not found.
- New code that `update.py` put in place is gone when the server starts again or the shell is loaded anew. Then the built-in brain runs.
- After the time limit the old brain is back at once, but the swap is only over when the call that was stuck has ended. No other swap can start before.
- The shell itself can only be replaced as before, with no machine running.
- virtax's 29 tests that need its test hooks do not run with a loaded brain.

## Files

| File | What |
|---|---|
| `split.py` | Makes the shell, or a brain, from virtax's source. It stops if the source is not what it expects |
| `shell.c`, `shell.h` | The shell and the switch |
| `gate.c` | The gate's look at a page |
| `brain.c`, `layout.h` | What a brain offers, and the form of its table of records |
| `build.sh`, `load.sh` | Build the shell and two brains, and put the shell in place of virtax's module |
| `swap.py` | Orders a swap and waits for its end |
| `update.py`, `test_update.py` | A whole update in one command, and its test |
| `test_swap.py` | Swaps while a machine checks its memory, copies start, points are taken, layers merge and memory is put away on the disk |
| `hold.py` | Holds one call inside a brain: a swap must wait for it, give up at the limit, and undo |
| `test_trial.py` | Brains with a planted fault. Each does harm without the gate, and none with it. And one machine first |
| `test_fix.py` | The same under a real machine with copies, and a real fix: from the code of virtax 0.1.27 to 0.1.28 while it runs |
| `cost.py` | How fast memory faults are beside virtax's own module |
| `test_refuse.py` | Brains that do not fit, and brains that are in use |
| `virtax_tests.sh` | `hold.py`, then virtax's own tests of its module beside swaps without a break |

The two brains of `test_swap.py` and `virtax_tests.sh` are the same code under two names: there the swap is tested. `test_trial.py` and `test_fix.py` use code that differs.

## Related work

Replacing a kernel module that looks after the memory of machines is not new. [Vmem](https://arxiv.org/abs/2511.09961) of Alibaba Cloud and [Taiji](https://arxiv.org/abs/2511.09936) both split such a module into a part that stays and a part that is replaced, and both are in use on many servers. Linux can also replace single functions with its own live patches. This is our own code for virtax's module. It took nothing from theirs.

## Run a test

On GitHub: write it into [`TESTS`](TESTS), one line for each test, and push to `live-update`. [`live.yml`](../../.github/workflows/live.yml) gives each test six new servers.

- A push that changes only `.md` files starts nothing. Neither does one whose last commit message holds `[skip ci]`.
- A new push stops the run before it.
- virtax's programs are built once and kept for as long as `virtax/` and `setup/build.sh` stay as they are. After a change there the build takes about 30 minutes.

```bash
gh run list --branch live-update
gh run view RUN                 # its jobs, with their numbers
gh api repos/koushikch17/splinter/actions/jobs/JOB/logs     # once the job has ended
```

On a server of your own, after `setup/build.sh` and `setup/install.sh`. **`load.sh` stops virtax and ends every machine on that server**, and a fault in the module can crash it. Use one you can spare, with Linux 6.17 or later:

```bash
module/live/build.sh ~/module      # builds the modules, loads nothing
module/live/load.sh ~/module       # puts the new virtax_host in place of the old one
proof/run.sh module/live/test_swap.py ~/module
```

The small test that came first is in [`module/first`](../first). It replaced only the two functions that answer a memory fault.
