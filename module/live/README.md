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

A page that is found wrong is not mapped. The shell puts the page in the machine's own layer back as it was before the fault, the old brain returns, and the machine's next try goes there. The machine sees a slow memory access.

A point that is taken meanwhile gives the machine a new top layer, and a merge fewer layers. Both wait for every fault under way before the old list of layers goes. So a fault has the list from when it locked its page or the one that is there now, and the gate looks at both. It does not have to wait for the point, and it does not guess.

### One machine first

With `first` set to the process of a machine's monitor, a new brain gets the faults of that machine only. Everything else stays with the old brain, and both work on the same records at the same time. Write 1 to `all` and every machine follows, still on trial. If the first machine ends, the old brain stays.

### When new code hangs or crashes

No look at a page helps against that, because no page comes. On trial the shell knows each fault that is inside the new brain, and since when.

- **It crashes.** Linux ends the task there and then. Within about a second the shell sees it, brings the old brain back, and gives back what the task held here: the page as it was, the lock, and its place in the brain. So the new brain can be taken out and the next swap can start.
- **It hangs.** After `limit_ms` the old brain comes back. Nobody can take a task out of code in which it still runs, so the swap is only over when it ends.

Whoever made that call is lost. Everybody else goes on. That is why `update.py` first has an exam, where the one who is lost is no machine.

| File in `/sys/module/virtax_host/parameters` | What |
|---|---|
| `brain` | The current brain. Write the name of a loaded one, or `built-in`, to swap to it |
| `state` | `idle`, `first`, `draining`, `trial` or `undoing` |
| `last` | How the last swap ended: `none`, `done`, `limit`, `undone`, `expired`, `wrong`, `stuck` in a fault, `crashed`, or `gone` with the first machine |
| `limit_ms`, `trial_ms` | The time limit (10000), and the time on trial (0: no trial) |
| `first`, `all` | One machine first: the process of its monitor, then write 1 |
| `confirm`, `undo` | Write 1. `confirm` says "try again" while a fault has been in the new brain for more than a second |
| `show` | On trial: write a monitor's process and a number from 0, and that machine asks again for its pages in that piece of 64 MiB |
| `faults_timed`, `faults_ns` | How many faults were timed, and how long they took together |
| `wrong` | The last wrong thing the gate saw |
| `check_trial`, `check_always` | The gate on trial (Y), and also without a trial (N): then it only counts |
| `pages_checked`, `pages_unsure`, `pages_wrong` | What the gate counted |
| `swaps`, `undos`, `refused`, `drain_us` | Counts, and how long the last swap waited at most |
| `calls` | How often each brain was called, by way in |

## A whole update in one command

```bash
sudo python3 module/live/update.py ~/module /usr/src/virtax-host-NEW
```

It goes up step by step, and at each step the old code comes back when something is wrong:

1. **Build and load.** Code that does not build, or whose records differ, changes nothing.
2. **The exam** (`exam.py`). The new code serves memory that belongs to no machine: pages with data, without, and of zeros, above a shared layer. A process reads and writes all of it and compares every byte.
3. **One machine.** It is made to ask again for all its pages (`show`), since a machine that runs for long asks for few by itself.
4. **All machines**, and each of them shows its pages too. Then the code is kept.

On the two trials the gate must have looked at enough pages (`--pages`, 20) for long enough (`--seconds`, 20), and found none wrong. Code that takes more than 10 times as long for a fault as the old, and more than 2 ms, is not kept either. That is judged after 5 seconds, since the first pages may all come from the disk. When the command is stopped it goes back. When it is killed, the module brings the old code back by itself once its time is over, and the next update takes away what the exam left.

`test_update.py` passed on 6 of 6 servers ([53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576)). Under a machine in use, with copies starting and points being taken, the command

- changed nothing for code that does not build, and for code whose records differ,
- stopped code with a planted fault in the exam, after 0.3 s at most, and no machine ever had it. With the exam cut out of the command the same code did reach a machine, and the gate stopped it there,
- stopped a fault that only real machines meet at the first machine,
- went back when it saw too little, when it was stopped, and when it was killed,
- brought all machines to the code of virtax 0.1.27, then to 0.1.28 and then to 0.1.30, in about a minute each with the build.

The module's code is the same in 0.1.28, 0.1.29 and 0.1.30. Only its version number differs.

Nothing else here needs this command.

## Results

All numbers are from new GitHub servers, six for each test, in run [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969) (commit `0b1b2ca`). `test_update.py` and three of the hard tests ran again in [53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576) (commit `a5578ed`), see [below](#what-failed-on-the-way).

| Test | Servers that passed | What was seen |
|---|---|---|
| `test_swap.py` | 6 of 6 | 1,001 swaps on each server, 6,006 in all, and each ended well. Meanwhile a machine checked its memory, 466 copies started, points were taken, layers merged and memory went to the disk. No wrong byte. The same machine in the same process |
| `test_trial.py` | 6 of 6 | 15 of 15 planted faults were stopped. 14 of them did harm without the gate; the last is a race that no test can order |
| `test_fix.py` | 6 of 6 | Under a real machine all 13 faults tried were found within 0.45 s. Good code on trial was not blamed while memory was short. The machine went from the code of virtax 0.1.27 to 0.1.28. One machine first worked |
| `test_refuse.py` | 6 of 6 | Brains whose records differ are refused, and say where |
| `test_update.py` | 6 of 6 | A whole update in one command, see above |
| `virtax_tests.sh` | 6 of 6 | virtax's own 106 tests beside 43,573 swaps |
| `test_hard.py` | see below | |

### The hard tests

`test_hard.py` was written to break this. Seven machines check their memory all the time while it runs.

| Attack | Servers that passed | What was seen |
|---|---|---|
| `storm` | 6 of 6 | 300 swaps on each server, each with another machine first, and undone, run out of time or cut off at a random moment. Some of those machines were killed meanwhile. Each swap ended as it said |
| `command` | 6 of 6 | Two updates at once, updates killed at random moments and in the middle of the exam, and the first machine killed under them. Nothing was left behind in the module |
| `bad` | 6 of 6 | Code that is wrong only on machines that do not go first, and right code that takes 50 ms for each fault. None was kept |
| `hang`, `crash` | 6 of 6 each | Code that never comes back from a fault, or crashes the kernel in it. The exam caught it, and no machine had it |
| `hang1`, `crash1` | 6 of 6 each | The same, on one real machine only. That machine was lost, all others went on |
| `late` | 6 of 6 | Code that begins to hang a few seconds before it would be kept. It was not kept |
| `locked` | 6 of 6 | Code that crashes while it holds a lock. Afterwards memory still went to the disk, and the next update went well |
| `rare` | 6 of 6 | Code that is wrong once in 1,000 faults was stopped 18 of 18 times, and once in 10,000 also 18 of 18 times. Once in 100,000: 6 of 12 times. **The other 6 times it was kept** |
| `press` | 18 of 18 | 198 updates to right code, back and forth, while half of the memory or more had to go to the disk, every processor was busy, copies started and points were taken. None was refused, 344 million pages were looked at, and none was called wrong |

After each crash the next update went well without a new start of the server. After a hang it could not start.

### What failed on the way

These tests found faults in our own work, and that was their purpose. Each of these is mended, and the test that found it is still there.

- Code that was right but very slow was kept each time.
- Code that hangs or crashes could reach every machine, and the whole server was lost. That is why there is an exam.
- Code that was wrong only on other machines than the first was kept on 3 of 6 servers, since settled machines ask for few pages. That is why they are made to show them.
- Code that began to hang in the last seconds was kept on 2 of 6 servers.
- An update that was killed in its exam left the exam's memory in the module.
- Once in 63 updates right code was called slow after half a second, because its first pages came from the disk. In run [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969) that is the one failure of `press`. Since it was mended, 198 such updates on 18 servers went well.

- While a point was taken, the gate could not tell and let the page pass. In an emulated server with programs for machines, which took points without a break, bad code got a wrong page through in 4 of 80 trials. With long waits built into the point and the fault it was 8 of 55. Now the gate looks at both lists of layers, and it was 0 of 40 and 0 of 55.

In the same run `test_update.py` failed on all 6 servers and `command` on 1. There the tests were wrong: the first still expected bad code to reach one machine, and the exam had stopped it before.

### More numbers

**The real fix.** In virtax 0.1.27, an order to keep no memory at all makes every machine on the server wait for room that never comes. 0.1.28 refuses such an order. The test brings a running machine to the old code, shows that it stands still, lets it go, and brings it to the new code. Then the same order is refused and the machine runs on.

**False alarms.** With the gate looking at every page and only right brains at work, it looked at 608 million pages in `test_swap.py` and `virtax_tests.sh` and called none wrong. For 0.3 % of them it could not tell, because a point was taken meanwhile. Since the gate knows both lists of layers it looked at 244 million pages in `virtax_tests.sh` on three servers, called none wrong and could tell for every one (runs [53230025115](https://github.com/koushikch17/splinter/actions/runs/53230025115) and [53236440018](https://github.com/koushikch17/splinter/actions/runs/53236440018)). On two of these three servers the test of free memory named below failed, and on one of them the other one too.

**What a swap costs.** New calls go to the new brain at once. In `test_swap.py` the old brain was empty after 5 to 17 ms at the median, and after 2.0 s at most. No machine is stopped for that time.

**What the split costs.** Memory faults are answered at 96 to 98 % of the speed of virtax's own module. With every page looked at, as on trial, it was 65 to 74 % before the gate learned to read pages that may be broken, and is 68 % since. It is virtax's own measure, in turn on the same server.

**virtax's own tests.** Two kinds among virtax's 106 tests depend on the server they run on. They fail now and then, also on virtax's own module with none of our code and no swap.

- *Free memory* (`removal::nothing_is_left_once_everything_is_removed`). It fails when Linux's free memory is more than 256 MiB lower after nine rounds than after two. In whole runs it failed on virtax's own module on 2 of 6 servers, where it fell by 445 and 499 MiB ([53139523726](https://github.com/koushikch17/splinter/actions/runs/53139523726)), and on 0 of 2 ([53240739289](https://github.com/koushikch17/splinter/actions/runs/53240739289)). With the repair in our module and swaps it failed on 3 of 5, by a little over 256, by 315 and by 338 MiB (the same run, [53230025115](https://github.com/koushikch17/splinter/actions/runs/53230025115) and [53236440018](https://github.com/koushikch17/splinter/actions/runs/53236440018)).

  `free_memory.sh` ran it 270 times, in turn on the same three servers ([53247229403](https://github.com/koushikch17/splinter/actions/runs/53247229403)). It would have failed 21 of 90 times on virtax's own module, 8 of 90 on ours, and 15 of 90 on ours beside swaps. The number it measures leaves out pages that have been given back and that each processor keeps for its next use, often more than 1 GiB in all. Free memory went up and down by up to 1,096 MiB within one test. Counted together with those pages it moved by 8 MiB at most, in all 243 tests after each server's first turn. In the first turn it only rose, as the server itself settled. Our module held no spare page and no layer two seconds after each test. So this is noise of the measure: we found no leak, and no memory that we give back late.
- *Giving up a large layer* (`giving_up::...holds_up_no_other_machines_work_in_the_module`, two tests). It needs a server that is slow enough to measure: nearly all failures said that giving up 512 MiB took less than 20 ms. On virtax's own module it failed on 1 of 6 servers ([53139523726](https://github.com/koushikch17/splinter/actions/runs/53139523726)) and on 1 of 2 ([53240739289](https://github.com/koushikch17/splinter/actions/runs/53240739289)). With the repair in our module and swaps it failed on 3 of 5. One of those three failed in another way: a call waited 16 ms while giving up took 23 ms, and a third is allowed. We have not run this test in turn on one server, so we cannot say that our module has no part in it.

## What it cannot do

- It replaces code, not records. A brain that needs other records is refused.
- The compiler knows where a field is, not what it means. Whoever changes a meaning, the order of the locks or the states of a page must change `VIRTAX_RULES` in `layout.h` by hand.
- The gate looks at faults. It does not see what a brain does in an order, a merge or while it puts memory away, and it cannot know whether bytes that come back from the disk are right.
- A page that the machine owns already is not compared when it is written to, as nothing else holds what must be in it. When it is read, it is compared with what the machine's own layer holds at that moment. So new code that spoils a machine's own page in place is not seen.
- A failed page is not read. While the repair is off, which is only so before `arm` of the attached module, the gate cannot tell for such a page. It counts it as unsure and lets it pass as virtax does, and `update.py` then does not keep the new code.
- Undo brings the old code back. It takes back the page that was refused, and nothing else that the new code wrote. Marks that say "this page was written" may stay: then the next point saves a page too many.
- "One machine first" is about faults. To make room, the new brain may put away pages of other machines too.
- If the server really runs out of memory during a trial, the new brain is blamed for it and the old one comes back.
- A trial only shows what machines do meanwhile. New code that is wrong in a way nobody meets before you confirm is not found. Code that was wrong once in 100,000 faults was kept half of the times.
- New code that `update.py` put in place is gone when the server starts again or the shell is loaded anew. Then the built-in brain runs.
- After the time limit the old brain is back at once, but the swap is only over when the call that was stuck has ended. No other swap can start before. When a fault hangs for ever, that means a new start of the server.
- Who meets a hang or a crash in new code is lost. The exam is there so that it is no machine, but code can pass the exam and hang later.
- New code that crashes while it holds the module's one big lock stops every machine. The shell does not open that lock, because what it guards may be half changed. And Linux itself may be harmed by any crash in the kernel.
- New code that writes where it should not, in the memory of Linux or of others, is not stopped. It runs in the kernel like any module.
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
| `exam.py` | Memory of no machine, for the exam of new code |
| `test_hard.py` | Attacks on all of it: see [The hard tests](#the-hard-tests) |
| `test_swap.py` | Swaps while a machine checks its memory, copies start, points are taken, layers merge and memory is put away on the disk |
| `hold.py` | Holds one call inside a brain: a swap must wait for it, give up at the limit, and undo |
| `test_trial.py` | Brains with a planted fault. Each does harm without the gate, and none with it. And one machine first |
| `test_fix.py` | The same under a real machine with copies, and a real fix: from the code of virtax 0.1.27 to 0.1.28 while it runs |
| `cost.py` | How fast memory faults are beside virtax's own module |
| `test_refuse.py` | Brains that do not fit, and brains that are in use |
| `old_tests.sh` | Runs several of these, and those of `module/repair`, one after the other on one server, each with the module loaded anew |
| `virtax_tests.sh` | `hold.py`, then virtax's own tests of its module beside swaps without a break |
| `free_memory.sh` | virtax's test of free memory again and again, in turn on its module and on ours |
| `swaps.sh` | The swaps without a break, for these two |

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
