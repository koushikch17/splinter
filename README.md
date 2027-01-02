# Splinter

**Splinter repairs a virtax server while its machines keep running.**

Team V's entry for the virtax holiday hackathon. [Try it in your browser](https://koushikch17.github.io/splinter/try/) · [Run it](#run-it) · [Results](#results) · [How it works](#how-it-works) · [Limits](#limits) · [What is new](#what-is-new)

![The same bad kernel code twice: without the check 3 of 5 machines get wrong bytes, with it 0 of 5. Then the same failed page twice: without the repair 5 of 5 machines end, with it 5 of 5 go on](docs/media/without-and-with.gif)

*The results of one run on real virtax machines ([53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141)). We planted the bad code and simulated the failed page. [Run it yourself](#run-it).*

Bad code in the kernel module, or one failed page, hits many machines at once. Splinter checks before it acts: each page that new code hands out, each page that it rebuilds, each cure. It handles three things:

| What goes wrong | What Splinter does | What it checks first |
|---|---|---|
| **New code for virtax's kernel module is wrong** | Lets the new code answer on trial, under running machines | Each page that the new code hands to a machine is compared first. At the first wrong one the old code comes back by itself. ([Not compared](docs/limits.md): writes to a page that the machine already owns) |
| **A page of memory fails that many machines share** | Rebuilds the page from others and puts it back under the machines | The page is put back only when its checksum matches |
| **A program is stuck because a few bytes in its memory are wrong** | Finds those bytes and writes the right values into the running machine | The cure must work on copies, and the wrong bytes must break a healthy copy |

The first two need no change to virtax. One command adds them to **virtax 0.1.30 as it is released, under its running machines**, and one takes them off again:

```console
$ sudo ./splinter attach
checking    the running virtax_host was built from the source we know      yes
checking    pages that failed before we came                               none
taking over the ways into the module                                       done
trial       our code answers, and its pages are compared                   kept
            42 pages compared, none was wrong
repair      spare pages for shared memory                                  on
            1 shared layer, 31269 pages protected
machines    7 before, 7 now, the same processes
```

(From run [53232329939](https://github.com/koushikch17/splinter/actions/runs/53232329939), with five machines. virtax keeps some processes ready for the next ones. The line about the trial got clearer words after it.)

## Results

All on real virtax machines, on new GitHub servers that we had never used before. We planted the bad code, and the failed pages are simulated.

| Test | Without the check, the repair or the heal | With it | Run |
|---|---|---|---|
| The same bad code goes into virtax's kernel module, five machines | 3 of 5 machines got wrong bytes | **0 of 5.** 20 wrong pages refused, and the old code was back by itself | [53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141) |
| A page fails that five machines share | 5 of 5 machines end | **5 of 5 go on** | [53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141) |
| Envoy lets nobody in, a real bug | Stuck until a restart, which drops its clients | **Found and healed on 10 of 10 servers.** Then 1000 of 1000 heals of running machines, each held for 1.1 ms at most | [53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486) |

**Everything at once, twice one hour on 6 servers** ([53245883018](https://github.com/koushikch17/splinter/actions/runs/53245883018), [53252375767](https://github.com/koushikch17/splinter/actions/runs/53252375767)). Machines worked, copies started, memory failed and the code was changed, all at the same time:

| | |
|---|---|
| Failed pages rebuilt | 30,140 of 30,140 |
| Bad versions caught | 119 of 119 |
| Takeovers of the released module, each given back | 120 of 120 |
| Times that machines compared their memory | 703,886, with 0 wrong bytes |
| Answers to Envoy's clients, one on each server, each running inside its machine | 3,059,244, none missing |
| Envoy's bug set off and healed | 36 of 37. The other heal was refused, and the machine was left as it was |

Both runs show red on GitHub. In the first hour our settings let no bad code in, and that test fails when it has caught none. In the second, the one refused heal ended the test on one of the six servers a few minutes early. [Every number, every run and everything that was not green](docs/proof.md).

**What it costs:**

- With the repair on, memory faults are answered at 95.3 % and 93.7 % of the speed of virtax's own module, on two servers. The slowest of 16 kinds of fault was at 74 %.
- While new code is on trial and every page is looked at, it is 68 %.
- Spares take 6.3 % more memory for a full shared layer.
- In the two hours, Envoy's clients once waited 961 ms, with memory put away to the disk. On virtax's own code the longest wait was 429 ms.

## Run it

**No server, one minute:** [the page in your browser](https://koushikch17.github.io/splinter/try/).

**One server, about five minutes.** Take one you can throw away: our code runs in its kernel, and a fault there can crash it. It needs Ubuntu 26.04 on x86-64, `/dev/kvm`, 16 GB of memory, 60 GB of free disk, passwordless sudo, and Secure Boot off.

```bash
git clone https://github.com/koushikch17/splinter && cd splinter
module/attach/stock.sh          # installs virtax 0.1.30 as it is released, and nothing of ours. About 2 minutes, for a new server only
. ~/splinter.env

proof/run.sh demo/attach.py     # both scenes below. ENDS its own five machines: run it with no other machine on the server
```

```console
1. BAD CODE goes into virtax's kernel module
   WITH the check      20 wrong pages refused, and the old code is back by itself     0 of 5 machines got a wrong byte
   WITHOUT the check   the same bad code goes on answering                            3 of 5 machines GOT WRONG BYTES

2. A PAGE OF MEMORY FAILS that all five machines share
   WITH the repair     the page is rebuilt from the others                            5 of 5 machines go on
   WITHOUT the repair  the page is lost                                               5 of 5 machines END
```

(From run [53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141). In the run before it, [53240742267](https://github.com/koushikch17/splinter/actions/runs/53240742267), 5 of 5 machines got wrong bytes without the check.)

On your own running machines, with `detach` at the end. Without a machine there is nothing to compare and nothing to protect, and `attach` says so:

```bash
sudo ./splinter attach          # takes the running module over. 10 to 20 seconds: the first time it builds our module too
sudo ./splinter status          # what is protected, and what was rebuilt
sudo ./splinter detach          # gives it back to virtax's own code. About 5 seconds
```

Attach refuses, and changes nothing, when it does not know the module that runs.

**The stuck program** needs virtax with our four patches. Take another new server:

```bash
git clone https://github.com/koushikch17/splinter && cd splinter
setup/build.sh                  # builds virtax with our patches: 13 minutes on 8 processors
setup/install.sh                # installs it as system services. ENDS every machine on this server
. ~/splinter.env
sudo -E env PATH=$PATH ./splinter demo      # a real bug of Envoy, found, proved and healed in 2 to 5 minutes
```

For a machine of your own, with a point from when it was healthy and one from now:

```bash
sudo -E env PATH=$PATH ./splinter find HEALTHY SICK --health CHECK.py     # writes certificate.json
sudo -E env PATH=$PATH ./splinter heal MACHINE --health CHECK.py          # practises on a copy first
```

## How it works

### 1. New code is not trusted

`virtax_host` is the kernel module that answers when a machine touches its memory. It cannot be unloaded while machines use it. Splinter changes its code under them, and checks the new code while it answers.

```mermaid
flowchart LR
  M["Running machines"] -->|"touch a page"| V["virtax_host,<br/>as released"]
  V -->|"Linux live patch:<br/>17 ways in"| S["Splinter's fixed part"]
  S --> O["Old code:<br/>virtax's own"]
  S --> N["New code,<br/>on trial"]
  N -->|"a page for the machine"| G{"The page that<br/>must be there?"}
  G -->|yes| M
  G -->|"no: refuse it,<br/>old code answers again"| O
  O --> M
```

- **Nothing is copied.** Old and new code work on virtax's own records, under virtax's own locks. So going back only means that the next call goes to the old code.
- **What the new code is.** During attach it is our own build of virtax's source. After that, [other code can go on trial the same way](module/live/README.md).
- **The check is code of its own.** It uses none of the new code. It reads virtax's records itself and works out which page is right. A machine that met a wrong page tries again and gets the right one from the old code. It sees one slow memory access.
- **Attach knows what it takes over.** It builds virtax's module again from its source, and goes on only when the build ID is the one of the module that runs.

A plain Linux live patch is enough for one small fix, but it does not judge the new code and does not go back by itself.

[The takeover](module/attach/README.md), [the check and the way back](module/live/README.md).

### 2. A failed page is rebuilt

For every 16 shared pages there is one spare, and each page has a checksum. When a page fails, it is rebuilt from the others, compared with its checksum, and put in its place in every machine. A page whose checksum doesn't match is never used. What cannot be rebuilt is given to nobody: a machine that asks for it ends, and the others go on. All this works while points are taken, copies start, layers merge and memory is put away to the disk. [More](module/repair/README.md).

### 3. A stuck program is healed

A server can be stuck while all its programs still run. Splinter gets two points (virtax's snapshots with memory) of the same machine, one healthy and one sick, and a health check. It is not told what the bug is.

[![A recorded run: Envoy is stuck, Splinter tries copies, finds one wrong word and puts it right](docs/media/recorded-run.gif)](https://koushikch17.github.io/splinter/try/)

*A recorded run with Envoy on virtax, sped up. [In the browser](https://koushikch17.github.io/splinter/try/) you can watch it again, or break and heal a small Linux machine yourself.*

```mermaid
flowchart LR
  A["Healthy point"] --> X["Copies of the sick machine<br/>with some healthy memory"]
  B["Sick point"] --> X
  X -->|"smaller and<br/>smaller pieces"| W["A few bytes"]
  W --> P["Proof both ways:<br/>cures the sick copies,<br/>breaks the healthy ones"]
  P --> C["Practice on<br/>a fresh copy"]
  C --> H["Heal the running machine:<br/>all bytes or none"]
```

**An example:** Envoy's count of connections fell below zero, and then it let nobody in. Splinter tried 361 copies and found one word, `ffffffffffffffff` where the healthy machine has `1`. The healthy value cured 8 of 8 sick copies, and the sick value broke 8 of 8 healthy ones.

Splinter found and healed three real bugs, and each needed one word of 8 bytes:

| Bug | Words that differed, in one run | Healed on |
|---|---|---|
| [Envoy issue 50320](docs/bugs.md#a-real-bug-envoy-issue-50320): a count of connections falls below zero | 169,157 | 10 of 10 servers |
| [virtax issue 3139](docs/bugs.md#a-second-bug-virtax-issue-3139): virtax's own fabric speaker installs no routes any more | 216,016 | 6 of 6 servers, and 6 of 6 once more |
| [nginx's `limit_conn`](docs/bugs.md#a-third-bug-nginxs-limit_conn-after-a-worker-died): a dead worker's connections stay counted | 283,069 | 6 of 6 servers, after we made the health check stricter |

This repairs the machine's state, not the bug that caused it. [How the search works](docs/search.md).

**Why not just restart?** If you can afford to lose the open connections and what the program holds in memory, restart it: that is simpler. Splinter keeps both. In our Envoy test a client that ran inside the machine stayed connected, and all 20 values stored after the healthy point were still there. Finding the fix takes minutes, sometimes more than half an hour, and the machine stays stuck until then. The heal itself holds it for some milliseconds.

## What it does with virtax

- **The kernel module:** takes over `virtax_host` under its machines, checks each page it gives on trial, rebuilds its shared pages, and gives it back.
- **Points and copies:** each search starts a hundred to several hundred copies of one machine, each with other memory.
- **The monitor, the worker, the control node and `vx`:** a new order, `vx machine heal`, goes through all four. It pauses the machine, compares up to 64 words, and writes all of them or none.
- **The fabric speaker:** a real bug of virtax itself, found and healed.

## What was hard

- **Changing code that cannot be unloaded.** Each fault of each machine goes through that module. The takeover happens in the middle of them, and a task may still be inside the old code. Linux moves the tasks over one by one, so both codes must be right together.
- **Judging a page without trusting who gives it.** While virtax takes a point or merges layers, two answers can be right at the same moment. The check has to know both, or it blames good code.
- **Reading memory that may be broken.** Reading a broken page in the ordinary way crashes Linux. We saw it happen in our own control test. So the repair and the check read such pages in a way that survives it, and attach refuses on a processor that cannot do that.
- **Giving the module back.** A failed page can be on its way to the disk at that moment. Detach waits for the disk. In the test without that wait, every look was wrong.
- **Finding one word in 169,157.** Most mixed machines die of old addresses, and another wrong word can hide the cure. The order of the search is what makes it end.

## Limits

These matter most. [All of them](docs/limits.md).

- Nothing ran on bare metal, and no memory chip was broken. Our servers were virtual machines, and the failures are simulated.
- x86-64, one server, Secure Boot off. Attach works with virtax 0.1.30 on Ubuntu 26.04.
- The check compares the pages that new code hands out. It does not see everything that bad code can do: when a machine writes to a page that it already owns, there is nothing to compare with. Code that was wrong once in 100,000 faults was kept 6 of 12 times.
- New code that hangs or crashes takes the machine with it that met it. The old code comes back by itself during the trial, not later, and what bad code wrote elsewhere stays.
- Only memory that machines share is rebuilt. Memory that one machine wrote for itself is not.
- Attach lasts until `detach` or until the server starts again. It does not bring a server to another virtax release for good.
- A stuck program needs a healthy point, our patches, and a good health check. Of twelve planted faults ten were healed, one was refused and one was not solved.
- A heal that does not help is taken back, but only if its words still hold what we wrote. If one has changed since, nothing is taken back, and Splinter says so and keeps the undo file. What the program did in between is never undone.

## What is new

**Everything in this repository was made during the hackathon** (21 December 2026 to 2 January 2027). Its first commit is from 30 December 2026. It builds on virtax at the commit in [`virtax/COMMIT`](virtax/COMMIT), and we added to it in two places:

- **The kernel module**, in [`module/`](module): the takeover, the check, the way back and the repair. With attach, virtax's own module stays as it was released.
- **virtax's programs**, in four patches in [`virtax/patches`](virtax/patches): start a machine from a point with some memory from elsewhere, and `vx machine heal`.

The search, the proof, the tests and the page in the browser are ours too.

What was there before, and is not ours:

- virtax: points, copies of disks and machines, the module's own code, and everything else we do not touch.
- Envoy, Redis, nginx and FRR, which run in the test machines as they were released.
- The idea of halving a difference until only what matters is left: delta debugging, by Andreas Zeller.
- Spare pages made with XOR, and checksums: the idea of RAID.
- Linux's live patching, which sends the calls to us, and the idea of taking over a part of a running Linux that was not prepared for it: [Plugsched](https://github.com/aliyun/plugsched) did it for the scheduler.
- Replacing a module that looks after the memory of machines: [Vmem](https://arxiv.org/abs/2511.09961) and [Taiji](https://arxiv.org/abs/2511.09936) do it in other systems. We took no code from them.
- The report of virtax issue 3139, by LSUDOKO.

## What is in the repository

| Path | What |
|---|---|
| `virtax/COMMIT` | The virtax commit our changes go on |
| `virtax/patches/` | Our changes to virtax, in order, each with its tests |
| `splinter` | The command: `attach`, `status`, `detach`, and `find`, `heal`, `demo` |
| `demo/attach.py` | Bad code with the check and without, and a failed page with the repair and without |
| `module/attach/` | Takes over virtax's released module while it runs, and gives it back |
| `module/repair/` | Failed shared memory is rebuilt under running machines |
| `module/live/` | The code of virtax's module is replaced under running machines |
| `module/first/` | The small tests that both grew out of |
| `search/` | The search, for one word and for several, and the certificate it writes |
| `faults/` | Twelve planted faults to try the search on |
| `setup/` | Builds virtax with the changes and installs it on one server |
| `mixed/` | Starts mixed machines, tests them, and names the words that were found |
| `envoy/` | A real Envoy bug, found and healed on virtax |
| `speaker/` | A bug of virtax itself, found and healed the same way |
| `nginx/` | nginx's count of connections after a worker died, found and healed the same way |
| `heal/` | Heals a machine after practising on a copy, and tests the `Heal` order on a running machine |
| `judge/` | For a judge: the heal cut off at every step, a second program that checks the records, and a page to try it on |
| `docs/` | The proof, the three bugs, the search and all limits, in full |
| `proof/`, `.github/` | Runs our tests on new GitHub servers |
| `qemu/` | The same questions answered with QEMU, and its results |

To check our numbers yourself: each one has its run on GitHub or the log of our own server, [`proof/`](proof) has the tests, and [`judge/`](judge) has a second program that works the results out again from the raw records.

## Licenses

| What | License |
|---|---|
| Our own programs and tests: everything that is not named below | [MIT](LICENSE), Copyright (c) 2026 Team V |
| Everything in `module/` | [GPL-2.0-only](module/LICENSE), as virtax's kernel module, with which it is built |
| [`virtax/patches/`](virtax/patches/LICENSE), which changes virtax | virtax's own: [Apache-2.0](virtax/patches/LICENSES/Apache-2.0.txt) for the `vx` command and the API, and [PolyForm Noncommercial 1.0.0](virtax/patches/LICENSES/PolyForm-Noncommercial-1.0.0.md) with the [Virtax Small Company Exception](virtax/patches/LICENSES/LicenseRef-Virtax-Small-Company-Exception.md) for the rest |

For `virtax/patches/`: Required Notice: Copyright (c) 2026 Azin Tech Operating Company B.V.

On the [`try-it`](https://github.com/koushikch17/splinter/tree/try-it) branch, `try/v86` and `try/linux` are not ours and keep their own licences, listed in [`try/SOURCES.txt`](https://github.com/koushikch17/splinter/blob/try-it/try/SOURCES.txt).
