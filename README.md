# Splinter

Team V's entry for the virtax holiday hackathon.

**Splinter repairs memory under running machines, and believes nothing until it is checked: not the cure, not the rebuilt page, not the new code.**

**[Try it in your browser](https://koushikch17.github.io/splinter/try/):** watch a recorded run, or break and heal a small Linux machine yourself.

| What goes wrong | What Splinter does | What it checks first |
|---|---|---|
| **virtax's kernel module needs new code, and new code can be wrong** | Takes over the released module while machines run, and lets the new code answer on trial | Each page that the new code hands to a machine is compared first. At the first wrong one the old code comes back by itself. ([Not compared](#limits): writes to a page that the machine already owns) |
| **A page of memory fails that many machines share** | Rebuilds the page from the others and puts it back under the machines | The page is put back only when its checksum matches |
| **A program is stuck because a few bytes in its memory are wrong** | Finds those bytes and writes the right values into the running machine | The cure must work on copies, and the wrong bytes must break a healthy copy. Then it is practised on a copy first |

The first two need nothing of ours in virtax: `splinter attach` adds them to virtax 0.1.30 as it is released, under its running machines, and `splinter detach` takes them off again. The third needs our four patches in virtax's programs.

```console
$ sudo ./splinter attach
checking    the running virtax_host was built from the source we know      yes
checking    pages that failed before we came                               none
taking over the ways into the module                                       done
trial       our code answers, and its pages are compared                    kept
            42 pages compared, none was wrong
repair      spare pages for shared memory                                  on
            1 shared layer, 31269 pages protected
machines    7 before, 7 now, the same processes
```

(From run [53232329939](https://github.com/koushikch17/splinter/actions/runs/53232329939). That test had five machines. virtax keeps some of these processes ready for the next ones. The line about the trial got clearer words after it.)

## Try it

**Without a server:** open [`judge/page/index.html`](judge/page/index.html) in a browser, and look for the wrong word yourself in recorded copies of real machines.

**With a server.** Take one you can throw away: our code runs in its kernel, and a fault there can crash it. It needs Ubuntu 26.04 on x86-64, `/dev/kvm`, 16 GB of memory, 60 GB of free disk, passwordless sudo, and Secure Boot off.

```bash
git clone https://github.com/koushikch17/splinter && cd splinter
module/attach/stock.sh          # installs virtax 0.1.30 as it is released, and nothing of ours. About 2 minutes, for a new server only
. ~/splinter.env                # now start some machines with vx, if you like

sudo ./splinter attach          # takes the running module over. 10 to 20 seconds: the first time it builds our module too
sudo ./splinter status          # what is protected, and what was rebuilt
sudo ./splinter detach          # gives it back to virtax's own code. About 5 seconds
```

Without a machine there is nothing to compare and nothing to protect, and `attach` says so. The two scenes below start their own. None of these three commands ended a machine in our tests. Attach refuses, and changes nothing, when it does not know the module that runs. [More about it](module/attach/README.md).

**See the harm, and see it stopped.** Two scenes on the same server, after `detach`, each with five new machines that compare their own memory all the time:

```bash
proof/run.sh demo/attach.py     # ENDS its own five machines in the second scene. Run it with no other machine on the server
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

1. The same bad code goes in twice. With the check, its first wrong page is refused, the old code is back, and no machine notices. Without the check, machines find wrong bytes.
2. One shared page fails. With the repair all five machines go on. Without it all five end.

We planted the bad code, and we simulate the failed page. A switch for tests turns the check or the repair off.

**The stuck program** needs virtax with our patches. Take another new server:

```bash
setup/build.sh                  # in a clone of this repository. Builds virtax with our patches: 13 minutes on 8 processors
setup/install.sh                # installs it as system services. ENDS every machine on this server
. ~/splinter.env
sudo -E env PATH=$PATH ./splinter demo      # a real bug of Envoy, found, proved and healed in 2 to 5 minutes
```

## What is proved, and where

All of this ran on new GitHub servers, unless it says "our server". Each number has its run. "Real machines" are virtax machines; "processes" are ordinary programs that use virtax's memory as a machine does.

### All of it at once

One server with virtax's own kernel module and our patched programs, 25 minutes, run [53232329939](https://github.com/koushikch17/splinter/actions/runs/53232329939). The module was taken over and given back three times. Five machines compared their memory, and a sixth ran Envoy and Redis. Meanwhile:

| What we did | What came of it |
|---|---|
| A shared page failed about once a second | 1,088 of 1,088 rebuilt, and right in all five machines |
| The code that answers was changed 54 times, three of them for the takeovers | The machines went on |
| Bad code went in 3 times | Caught 3 of 3 times, old code back |
| Envoy's real bug was set off 6 times | Healed 6 of 6 times |
| Copies started and points were taken | 2,492 of each, and every copy was right |
| The machines looked at their memory | 26,462 looks at 16 MiB, 0 wrong bytes. None ended, and no Linux started again |
| A client of Envoy asked without a pause, on one connection. The client ran inside the machine | 110,904 answers, none missing and none twice. Its longest wait was 161 ms with us and 109 ms on virtax's own code, where it was 235 ms once while the test began. On the slowest server we had it was 551 ms with us and 264 ms on virtax's own code ([53235472238](https://github.com/koushikch17/splinter/actions/runs/53235472238)) |

**The same on the finished version, 12 minutes on each of 3 servers**, run [53240735772](https://github.com/koushikch17/splinter/actions/runs/53240735772). Taken over and given back 10 times, with memory put away to the disk in half of them. 1,420 of 1,420 failed pages were rebuilt, 12 of 12 bad versions were caught, 3,633 copies started and were right, and the client got all of its 169,978 answers. The machines looked at their memory 38,238 times and found 0 wrong bytes. No heal was due in these 12 minutes.

**The long test: twice one hour on 6 servers**, runs [53245883018](https://github.com/koushikch17/splinter/actions/runs/53245883018) and [53252375767](https://github.com/koushikch17/splinter/actions/runs/53252375767). Four servers ran virtax as it is released, two ran our patched programs. In each hour the module was taken over and given back 10 times on each server, and memory was put away to the disk in half of them.

| | First hour | Second hour |
|---|---|---|
| Failed pages rebuilt | 15,076 of 15,076 | 15,064 of 15,064 |
| Changes of the code that answers | 796 | 795 |
| Bad versions caught, old code back | none came | 119 of 119 |
| Envoy healed while it ran | none came | 36 of 37. The other was refused, and the machine was left as it was |
| Copies started, each one right | 33,869 | 29,551 |
| Looks of the machines at their 16 MiB | 362,568, 0 wrong bytes | 341,318, 0 wrong bytes |
| Answers to the client, which ran inside the machine | 1,591,273, none missing | 1,467,971, none missing |
| The client's longest wait: virtax's own code, ours, ours with memory put away | 429, 418 and 424 ms | 282, 254 and 961 ms |

No machine ended and no Linux started again. Both runs are red on GitHub. Why is told under "What was not green" below.

### Each part

| What | Result | Look at |
|---|---|---|
| **New code on trial, on the released module** | | |
| Take over and give back, under real machines | 60 of 60 rounds on 3 servers, the same processes each time, 600 of 600 failed pages rebuilt. Also cut off in the middle, killed, and asked twice. Finished version: 20 of 20 rounds on one server, 200 of 200 pages, and another live patch that throws ours out | [53233079689](https://github.com/koushikch17/splinter/actions/runs/53233079689), [53240735772](https://github.com/koushikch17/splinter/actions/runs/53240735772), `module/attach/test_attach.py` |
| The same bad code with the check and without, under five real machines | With it: 29 pages refused, no machine noticed. Without it: 5 of 5 machines found wrong bytes. Two earlier runs: 33 and 16 refused, and 4 of 5 machines each | [53240735772](https://github.com/koushikch17/splinter/actions/runs/53240735772), [53221183615](https://github.com/koushikch17/splinter/actions/runs/53221183615), [53225445561](https://github.com/koushikch17/splinter/actions/runs/53225445561), `proof/controls.py gate` |
| 15 kinds of planted bad code, with processes | 15 of 15 stopped. 14 did harm without the check; the last is a race that no test can order | [53240735772](https://github.com/koushikch17/splinter/actions/runs/53240735772), `proof/faults.py` |
| A module built from other source, or for another build | Refused before anything is changed | [53232329939](https://github.com/koushikch17/splinter/actions/runs/53232329939), `proof/controls.py build` |
| Memory goes to the disk half of the time, and the module is taken over four times | 84 of 84 failed pages rebuilt, 3 of 3 bad versions caught, 0 wrong bytes | [53232329939](https://github.com/koushikch17/splinter/actions/runs/53232329939), `proof/long.py --away both` |
| Pages fail on their way to a disk that takes nothing, and the repair is switched off at that moment | `detach` waited until the disk had them, and nobody read a wrong byte, on 3 servers. Without that wait 230 of 230 looks were wrong | [53244194345](https://github.com/koushikch17/splinter/actions/runs/53244194345), [53244980918](https://github.com/koushikch17/splinter/actions/runs/53244980918), `proof/leaving.py` |
| What it costs | With the repair on, memory faults are answered at 95.3 % and 93.7 % of the speed of virtax's own module, on two servers. The lowest of 16 kinds of fault was 78 % on one and 74 % on the other. With every page looked at, as on trial, it is 67.9 % on both. After giving back it was 98.8 % and 99.8 %: so steady were the servers | [53240742267](https://github.com/koushikch17/splinter/actions/runs/53240742267), `proof/cost.sh` |
| **New code on trial, with our module in the place of virtax's** | | |
| The code is swapped under a machine in use | 6,006 of 6,006 swaps on 6 servers, 0 wrong bytes, the same process | [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969), `test_swap.py` |
| A whole update in one command: an exam, then one machine, then all | 36 of 36 servers, also under heavy load | [53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576), `test_update.py`, `test_hard.py` |
| **Failed memory** | | |
| One shared page fails and cannot be read any more, five real machines | With the repair 5 of 5 go on. Without it 5 of 5 end | [53225445561](https://github.com/koushikch17/splinter/actions/runs/53225445561), `proof/controls.py no-repair` |
| A second page is broken and nobody knows it yet | 120 of 120 times the server went on, and nobody got the lost page. With ordinary reads Linux reports a crash | [53225445561](https://github.com/koushikch17/splinter/actions/runs/53225445561), `proof/reads.py` |
| Pages fail while points are taken, machines start and go, layers merge and memory is put away. Our module in the place of virtax's | 193,201 failures on 9 servers, each rebuilt | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `test_moments.py` |
| What it costs | 6.3 % more memory for a full layer. A rebuild took about 0.1 ms | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `demo.py` |
| **A stuck program** | | |
| Envoy issue 50320, a real bug | Found, proved and healed on 10 of 10 servers; 1000 of 1000 heals of running machines; 0 of 1000 other words cured | [53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486), [`envoy/`](envoy) |
| virtax issue 3139, a real bug in virtax's own network program | Found, proved and healed on 6 of 6 servers, and on 6 of 6 once more | [53213161204](https://github.com/koushikch17/splinter/actions/runs/53213161204), [53194031556](https://github.com/koushikch17/splinter/actions/runs/53194031556), [`speaker/`](speaker) |
| nginx's `limit_conn` after a worker died, a third real program | Found, proved and healed on 6 of 6 servers, with a health check that we had to [make stricter](#a-third-bug-nginxs-limit_conn-after-a-worker-died) | [53218300841](https://github.com/koushikch17/splinter/actions/runs/53218300841), [53218853549](https://github.com/koushikch17/splinter/actions/runs/53218853549), [`nginx/`](nginx) |
| Two and three wrong words that only cure together, planted by us | Two words in 6 of 7 runs, three words in 6 of 7 | [53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198), [53206067648](https://github.com/koushikch17/splinter/actions/runs/53206067648), [below](#words-that-only-cure-together) |
| Twelve other faults, planted in Redis | 10 healed, 1 refused because the proof did not hold, 1 not solved. Two of the ten were refused until the search [proved such words together](#words-that-only-cure-together) | [53232659372](https://github.com/koushikch17/splinter/actions/runs/53232659372), one server for each fault, [`faults/`](faults) |
| The heal cut off at each of its steps, on our server | 860 cuts. 678 left the monitor alive, and none of these left a mix of old and new words. In the other 182 the monitor was killed, and the machine ended with it | records in [`judge/cut/results`](judge/cut/results) |
| A second program works the results out again from the raw records | It notices 29 kinds of changes in each of two records, and misses 6 known ones | [`judge/`](judge) |

**What was not green.** Nine runs named here are not green as a whole. In [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969) 94 of 102 servers passed; what failed was mended and ran again in [53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576) ([what it was](module/live/README.md#what-failed-on-the-way)). In [53206067648](https://github.com/koushikch17/splinter/actions/runs/53206067648) the searches that did not end in time failed. In [53235472238](https://github.com/koushikch17/splinter/actions/runs/53235472238) one of nine tests failed: the check did not say that it had skipped pages that had failed. It counts them now.

Of the runs on the finished version:

- [53245883018](https://github.com/koushikch17/splinter/actions/runs/53245883018), the first hour: our own settings were wrong. Bad code was due after five minutes, but each takeover lasted less. So none came, and the test fails when it has caught none. All its other checks passed on all 6 servers.
- [53252375767](https://github.com/koushikch17/splinter/actions/runs/53252375767), the second hour: 5 of 6 servers passed. On the sixth, the 18th heal of Envoy was refused. Splinter heals a fresh copy first, and in that copy the word changed once more before it could be written. So it left the machine alone. We did not find out what wrote to it. The test stops at the first such thing.
- [53240735772](https://github.com/koushikch17/splinter/actions/runs/53240735772): one control shows that reading a broken page in the ordinary way crashes Linux. It did, and the crashed server then never ended its job.
- [53240742267](https://github.com/koushikch17/splinter/actions/runs/53240742267): the test that heals Envoy while the module is attached stopped before it began. It took over with no machine running, and waited for spares that nobody needed. The test starts a machine first now, and passed in [53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141).
- [53244194345](https://github.com/koushikch17/splinter/actions/runs/53244194345) and [53244980918](https://github.com/koushikch17/splinter/actions/runs/53244980918): in 3 of 6 jobs no page failed at the moment when it was on its way to the disk, so there was nothing to show and the test said so. The other 3 are the servers in the table. The test tries more often now.

The code of our modules is the same in these runs and here. At the end each part ran once more on one commit: 11 of 11 servers in [53250362141](https://github.com/koushikch17/splinter/actions/runs/53250362141), and the tests of the swap on 4 of 4 in [53252343538](https://github.com/koushikch17/splinter/actions/runs/53252343538).

## How it works

### New code is not trusted

`virtax_host` is the kernel module that answers when a machine touches its memory. Linux does not let it go while machines run. Linux's own live patching sends its 17 ways in to a small fixed part of ours. That part chooses which code answers. virtax's own code stays loaded and works on the same records under the same locks, so nothing is copied, and going back only means that the next call goes there.

New code is on trial. For each page that it wants to give to a machine, the fixed part works out with code of its own which page is right, and compares. Only when a machine writes to a page that it already owns is there nothing to compare with. A wrong page is not given. The old code comes back, and the machine's next try goes there. The machine sees one slow memory access.

Changing virtax's module under running machines can be done in other ways too. This part is about what happens when the new code is bad. A plain Linux live patch is enough for one small fix, but it does not judge the new code and does not go back by itself.

[How the takeover works](module/attach/README.md), [how the check, the exam and the way back work](module/live/README.md).

### A failed page is rebuilt

For every 16 shared pages there is one spare, and each page has a checksum. When a page fails, it is rebuilt from the others, its checksum is compared, and it is put in its place in every machine. A page whose checksum doesn't match is never used. What cannot be rebuilt is given to nobody: a machine that asks for it ends, and the others go on. This goes on while points are taken, copies start and layers merge. [More](module/repair/README.md).

### A stuck program is healed

A server can be stuck while all its programs still run, because a few bytes in its memory are wrong. A restart cures it, but drops every connection and everything that was only in memory. Splinter needs two snapshots with memory (virtax calls them points) of the same machine, one from when it was healthy and one from now, and a health check. It is not told what the bug is.

1. **Mix.** Start a copy of the sick machine with some of its memory from the healthy one.
2. **Search.** Try smaller and smaller pieces until only the bytes that matter are left.
3. **Check both ways.** The healthy bytes must cure the sick machine, and the sick bytes must break the healthy one.
4. **Heal.** Cure a fresh copy first. Then pause the running machine for a moment, compare and write those bytes, and let it go on.

**An example.** Envoy 1.40.0 has a real bug ([issue 50320](#a-real-bug-envoy-issue-50320)): its count of connections can fall below zero, and then it lets nobody in. On our server the healthy and the sick memory differed in 169157 words. Splinter tried 361 copies and found one word, `ffffffffffffffff` where the healthy machine has `1` ([log](envoy/results/found-and-healed.txt)). That value cured 8 of 8 sick copies, and broke 8 of 8 healthy ones. The running machine was healed in a pause of 1.2 ms. No program was restarted, and the client, which ran inside the machine, stayed connected.

This repairs the machine's state. It does not fix the bug that caused it. The hard part is the search, as most mixed machines die: [how it gets around that](#the-search). For your own machine:

```bash
sudo -E env PATH=$PATH ./splinter find HEALTHY SICK --health CHECK.py     # writes certificate.json
sudo -E env PATH=$PATH ./splinter heal MACHINE --health CHECK.py          # practises on a copy first
```

## Limits

**Everything**

- Nothing ran on bare metal. All our servers were virtual machines themselves.
- Clusters of more than one server are not tested.
- x86-64 only. Attach was tried with virtax 0.1.30 on Ubuntu 26.04.

**Attach and new code** ([all of them](module/attach/README.md#what-it-cannot-do), [and of the check](module/live/README.md#what-it-cannot-do))

- Our module is not signed. A server with Secure Boot refuses it.
- The server must be able to build modules: virtax's source, a compiler and the headers of its Linux. A module that we cannot build again exactly is refused.
- It lasts until `detach` or until the server starts again. It does not bring a server to another virtax release for good. Detach before you update virtax.
- It replaces code, not records. New code whose records differ is refused.
- The check looks at the pages that machines ask for. A page that a machine already owns is not compared when it writes there, as nothing else holds what must be in it. So code that spoils such a page is not seen, nor is everything else that bad code can do. Code that was wrong once in 100,000 faults was kept 6 of 12 times ([53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969)).
- Going back brings the old code back. What bad code wrote elsewhere stays.
- Code that hangs or crashes takes the machine with it that met it. After code that hangs, our module cannot be taken out before the server starts again.
- Another live patch that replaces all others takes ours off. Attach is refused while another one is there.
- Giving back is not instant. Linux waits until each task has left our code.

**Failed memory**

- The failures are simulated: Linux is told that a page failed, and the page is overwritten or made unreadable. No chip was broken, and no processor reported a real memory error.
- Only memory that machines share is covered. Memory that one machine wrote for itself is not.
- A new layer has no spares for about a second. `status` counts the layers without.
- Spares take at most a sixteenth of the server's memory, for all machines together. One guest with an unusual memory pattern can use them up for all others.
- When a shared page broke and nobody noticed, the first machine that writes to it ends, although a spare exists. The others then get it back.
- A page under more than 256 machines is not repaired. Nor are two lost pages of one group of 16.
- A processor that cannot copy a broken page safely gets no repair, and attach is then refused.

**A stuck program**

- A machine with a network card is copied with its card, but each copy is alone on an empty network. So the health check must not need a neighbour. What virtax offers on the host itself, such as its name server, still hears the copies. Tried with a planted word on 3 servers ([53231541417](https://github.com/koushikch17/splinter/actions/runs/53231541417)).
- It needs our patches in virtax, and a point from when the machine was healthy, of the same start of its Linux.
- A machine that is moving to another server is refused.
- Of twelve planted faults one was refused and one was not solved. All three real bugs and eight of the ten healed faults needed one word, the other two needed two. Cures of several words were only tried with faults that we planted.
- The largest machine we tried had 512 MiB of memory and 4 processors.
- A cure is only as good as the health check. Nobody looks at what the check does not ask. [nginx showed us](#a-third-bug-nginxs-limit_conn-after-a-worker-died) twice what that means.
- The order of the search was made on these same bugs. Other bugs may take longer, or not be found.

## What is new

Everything in this repository was made during the hackathon (21 December 2026 to 2 January 2027). Its first commit is from 30 December 2026.

It builds on virtax at the commit in [`virtax/COMMIT`](virtax/COMMIT). We changed it in two places:

- **Its programs**, in four patches in [`virtax/patches`](virtax/patches). The monitor can start a machine from a point with some of its memory from elsewhere. And there is a new order, `vx machine heal`, that goes from the command through the control node and the worker to the monitor and changes words in a running machine. Only the heal of a stuck program needs these.
- **The code that runs in its place**, in `module/`. Our scripts take the source of virtax's kernel module and add to it when they build. With Attach virtax's own module stays as it was released.

What was there before, and is not ours:

- virtax: points, copies of disks and machines, the module's own code, and everything else we do not touch.
- Envoy, Redis, nginx and FRR, which run in the test machines as they were released.
- The idea of halving a difference until only what matters is left: delta debugging, by Andreas Zeller.
- Spare pages made with XOR, and checksums: the idea of RAID.
- Linux's live patching, which sends the calls to us, and the idea of taking over a part of a running Linux that was not prepared for it: [Plugsched](https://github.com/aliyun/plugsched) did it for the scheduler.
- Replacing a module that looks after the memory of machines: [Vmem](https://arxiv.org/abs/2511.09961) and [Taiji](https://arxiv.org/abs/2511.09936) do it in other systems. We took no code from them.
- The report of virtax issue 3139, by LSUDOKO.

**The closest other entry to the heal of a stuck program** is [Placebo](https://github.com/nsatoshie-afk/placebo). It also tries cures on copies, keeps an untreated copy beside them, and then treats the running machine. Its cures are actions: nudge a program, empty a pipe, cut a connection, end a program. It needs no healthy point and no change to virtax, and it frees programs that wait for each other. Splinter's cures are values in memory. It needs a healthy point and our patches, and it can repair a wrong number in a program that must go on running, such as Envoy's count. Ending Envoy cures that too, but drops its clients.

## Files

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
| `proof/`, `.github/` | Runs our tests on new GitHub servers |
| `qemu/` | The same questions answered with QEMU, and its results |

## A real bug: Envoy issue 50320

Envoy 1.40.0 stands in front of Redis and lets in at most 50 connections. A connection that comes while that limit is switched off is not counted, but is taken off the count when it closes. The count goes below zero, which reads as the largest number there is, and Envoy lets nobody in any more. Both programs still run.

```bash
sudo -E env PATH=$PATH python3 envoy/test_envoy.py     # 2 to 5 minutes
```

The test captures one machine while it is healthy and again once it is sick. The search gets those two points and a health check, and is not told what the bug is. Result on our server ([log](envoy/results/found-and-healed.txt)):

| Step | Result |
|---|---|
| Memory that differs | 1226 pages, 169157 words |
| Search | 361 machines, one word found: `ffffffffffffffff` in the sick machine, `1` in the healthy one |
| The healthy value in the sick machine | cured 8 of 8 |
| The sick value in the healthy machine | broken 8 of 8 |
| One other word in the sick machine | cured 0 of 8 |
| [Safe heal](#practise-first) of the running machine | the bug came again during the first practice and moved the count from -1 to -3, so nothing was written. The second try healed it, held for 1.2 ms |
| The client connected since before the bug, which runs inside the machine | still connected, and `1` is right: it is the one client |
| Redis | 20 of 20 values stored after the healthy point are there, no program was restarted |

What this does not do:

- It does not fix Envoy. The same steps break it again.
- A restart of Envoy cures it too, but it drops the clients connected through it.
- That run was made with an earlier order of the search. With [the order it has now](#the-search), ten runs on GitHub's servers tried 94 to 146 machines ([53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486)). We changed the order because of this bug and [virtax issue 3139](#a-second-bug-virtax-issue-3139), so other bugs may take longer.
- A cure is only as good as the health check. Nobody looks at what the check does not ask.

## A second bug: virtax issue 3139

[Issue 3139](https://github.com/boxd-sh/virtax/issues/3139) was reported by LSUDOKO and is fixed after virtax 0.1.28. virtax's fabric speaker learns routes from a network switch and checks that the switch is there (BFD). When the switch falls silent, the routes are taken away. When it comes back without that check, it tells its routes again, but the speaker still counts the check as failed and installs none of them.

```bash
sudo bash speaker/get-speaker.sh
sudo -E env PATH=$PATH python3 speaker/test_speaker.py     # mostly 4 to 12 minutes, sometimes 35
```

One machine holds the speaker of the released 0.1.28, which we did not compile, and a switch (FRR 10.5.0) in a network namespace of its own. The health check makes the switch tell one new route and looks whether the host installs it. The search is the one used for Envoy. This run was made with an earlier order of it ([log](speaker/results/found-and-healed.txt)):

| Step | Result |
|---|---|
| Memory that differs | 1889 pages, 216016 words |
| Search | 751 machines, one word found, in which one byte differs: `0000010100000008` in the sick machine, `0001010100000008` in the healthy one |
| The healthy value in the sick machine | cured 8 of 8 |
| The sick value in the healthy machine | broken 8 of 8 |
| One other word in the sick machine | cured 0 of 8 |
| Safe heal of the running machine | healed at the first try, held for 4.1 ms |
| The route told before the heal | installed without being told again |
| Programs | none was restarted |

By reading the code, that byte fits `checked` in the speaker's `LinkRoutes`. We did not confirm it with debug symbols. Starting the speaker again should cure it too; we did not try that.

## A third bug: nginx's limit_conn after a worker died

nginx counts the connections of `limit_conn` in memory that its processes share. A worker that is killed cannot take its connections off the count, so they stay counted although they are gone. The new worker goes on with the old count, and nginx answers 503 to new clients. A reload does not help. This is known: [a message on nginx's mailing list from 2012](https://mailman.nginx.org/pipermail/nginx/2012-April/033371.html) says that the numbers are not lowered when a worker crashes, and that an online upgrade clears them. We know of no ticket for it, and it is still so in nginx 1.29.8.

```bash
sudo -E env PATH=$PATH python3 nginx/test_nginx.py     # 2 to 8 minutes, depending on how soon the search finds it
```

The machine runs nginx from its own image with `limit_conn all 50`. One client is connected all the time and comes back when it is cut off. The healthy point is taken with only that client. Then 48 more come, the worker is killed with `kill -9`, and the first client comes back and gets the last place. From then on it is the only one connected, and every other client gets 503. The search is the one used for Envoy, without a change. This run was made with an earlier order of it ([log](nginx/results/found-and-healed.txt)):

| Step | Result |
|---|---|
| Memory that differs | 1825 pages, 283069 words |
| Search | 345 machines, one word found: `656c696600320500` in the sick machine, `656c696600010500` in the healthy one |
| The healthy value in the sick machine | cured 8 of 8 |
| The sick value in the healthy machine | broken 8 of 8 |
| One other word in the sick machine | cured 0 of 8 |
| `nginx -s reload`, on a copy | still sick |
| A restart of nginx, on a copy | cures it, but cuts the connected client off |
| Safe heal of the running machine | healed at the first try, held for 1.3 ms |
| The limit afterwards | exact: with the one client, 49 more are let in and the 51st gets 503. A later one is let in |
| The connected client, which runs inside the machine, and nginx's processes | never cut off, none restarted |

By reading nginx's code, the word fits its entry for this server: the length of the name (5), the count (50, or 1), and the first letters of the name (`file`).

The same test on new GitHub servers:

| Run | Servers that passed | |
|---|---|---|
| [53092499800](https://github.com/koushikch17/splinter/actions/runs/53092499800) | 3 of 3 | With an earlier order of the search: 97, 130 and 672 machines |
| [53194031609](https://github.com/koushikch17/splinter/actions/runs/53194031609) | 2 of 3 | The third took a wrong word for the cure, see below |
| [53213161294](https://github.com/koushikch17/splinter/actions/runs/53213161294) | 3 of 3 | The search goes on when the proof does not hold: 98, 122 and 504 machines |
| [53218300841](https://github.com/koushikch17/splinter/actions/runs/53218300841) | 3 of 3 | The health check also asks whether the limit still holds: 97, 124 and 173 machines |
| [53218853549](https://github.com/koushikch17/splinter/actions/runs/53218853549) | 3 of 3 | The same, and a copy with the limit switched off is tried too: 95, 96 and 96 machines |

Three things to know:

- **The cure is the count of the healthy point.** It is right here because one client is connected in both points. With another number of clients, the count would be wrong by the difference after the heal. nginx also removes the entry when the count falls to 0, so a healthy point with nobody connected would have no entry, and one word could not be the cure.
- **Our first health check could be fooled.** It asked three clients one after another. Some wrong mixes cut off the connected client, which frees one place, and that looked healthy. In one look at a whole round, all four groups that passed were of this kind. Since then the check asks three clients at the same time.
- **Our second health check could be fooled too.** In run 53194031609 the search took another word, where the healthy machine has `0`. It "cured" 8 of 8, but the sick value did not break a healthy machine, so the proof failed: the word does not repair the count, it switches the limit off. We tried each word that held 100 in nginx outside virtax, and exactly one does this. By reading nginx's code it is `ngx_http_variable_depth`. Now the check lets more clients come until one is refused, and a machine that refuses nobody is not healthy. The test also takes the limit out of nginx's settings on a copy, and the check noticed it on 3 of 3 servers. In the runs with this check no search met that word again, so this is the only proof of it on virtax. This check takes all free places for some milliseconds.

## The search

Most copies die of old addresses, and a group that stays sick may still hide the cure: another of its words can break the program in a way that looks just as sick. So the search goes from cheap to dear:

1. Words that hold no address, 8 pages at a time. This found Envoy's word on all ten servers of [53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486).
2. Words whose healthy value is no address, 8 pages at a time.
3. Words that hold no address again, 8 pages at a time, with other neighbours from far away.
4. All words, 4 pages at a time.
5. Words that hold no address, with other neighbours from far away, 4 pages at a time.
6. Large sets of words that were harmless so far, for [cures that need several words](#words-that-only-cure-together).
7. Then it splits the groups that killed something, and tries single pages, with another look for several words before the dearest part and at the end. It gives up after 4000 machines.

"From far away" is there because of the second bug. One of its tests needed 2560 machines and 35 minutes for the search, where the others needed about 200 and 3 minutes. Nothing hung. We looked at such pairs of points on new servers (`speaker/measure_groups.py`, runs [53091300036](https://github.com/koushikch17/splinter/actions/runs/53091300036), [53091906762](https://github.com/koushikch17/splinter/actions/runs/53091906762), [53094825438](https://github.com/koushikch17/splinter/actions/runs/53094825438) and [53098133301](https://github.com/koushikch17/splinter/actions/runs/53098133301)): a word close by, such as the size of a piece of the heap next door, kills the program in every group that holds the cure. The groups of step 3 were made of neighbours too at that time, so they held the same word again.

| Groups that hold the cure, in pairs of points of the second bug | Cured |
|---|---|
| Step 1 | 19 of 34 pairs |
| At least one of steps 1 to 3, as step 3 was before | 9 of 16 pairs |
| The same, as step 3 is now | 15 of 18 pairs |
| 8 pages in a random order, without addresses | 253 of 416 tries |
| 4 pages in a random order, without addresses | 347 of 416 tries |

Since step 3 was changed, the test of the second bug ran 42 times on new servers, and found, proved and healed it every time. In 36 runs the word was found in steps 1 to 3, and the whole test took 12 minutes at most. The other six took 18 to 35 minutes. So about one search in seven for this bug is still slow. Step 5 was changed twice during these runs; 14 of the 42 had steps 1 to 5 as above, and two of those were slow. All 42 were made before step 6 was added. They are in [53092776901](https://github.com/koushikch17/splinter/actions/runs/53092776901), [53094072872](https://github.com/koushikch17/splinter/actions/runs/53094072872), [53096158679](https://github.com/koushikch17/splinter/actions/runs/53096158679), [53098133301](https://github.com/koushikch17/splinter/actions/runs/53098133301) and [53099076798](https://github.com/koushikch17/splinter/actions/runs/53099076798).

With step 6 the test ran 12 times more and passed each time, with 134 to 529 machines in 4 to 9 minutes ([53194031556](https://github.com/koushikch17/splinter/actions/runs/53194031556), [53213161204](https://github.com/koushikch17/splinter/actions/runs/53213161204)). That is too few to say that the slow ones are gone.

`search/test_search.py` tests this without any machine.

### Words that only cure together

Some cures need several words in different places, and none of them cures alone. When no single place cures, the search looks for these (`search/together.py`). It does so for a short time before each part that takes many machines, and at the end with the last third of them:

1. It remembers which words were harmless: a group with them stayed sick and killed nothing.
2. It puts a large share of those words into one machine, other words each time. Of sets like these, about half are survived. All words at once always killed the machine.
3. When such a set cures, it leaves out part after part for as long as the rest still cures (delta debugging, after Zeller). A set that kills says nothing about the cure, so its part stays.
4. What killed a set is tried again beside a larger one.

The proof afterwards is the same as for one word. When it does not hold, the words are left out and the search goes on with the machines that are left. That was added after a search for nginx's bug took a word that switches the limit off for a cure, and ended there. The proof had refused it.

Two words can also be wrong at once where either healthy one is enough to cure. Then neither breaks a healthy machine alone, and both are left out. So `splinter find` also proves the words that were left out together, up to 16 of them. It takes out every word without which the proof still holds both ways. What is left counts only when each word cures alone every time, and when a healthy machine stays healthy every time that one of them is missing. The certificate then says so.

Two planted faults in Redis that were refused before have such words. `set-not-allowed` was found, proved and healed on 4 of 4 new servers, with 278 to 315 machines, and `clients-paused` on 2 of 2, with 177 and 183 ([53231823474](https://github.com/koushikch17/splinter/actions/runs/53231823474), [53232659372](https://github.com/koushikch17/splinter/actions/runs/53232659372)). Before, each was refused after some 1600 machines. Only `splinter find` does this. The tests of Envoy, nginx and the speaker call the search without it.

`search/test_two_words.py` plants a fault in two files of one machine. Both words must be right again. On new GitHub servers:

| | |
|---|---|
| Two words | found, proved both ways and healed in 6 of 7 runs, with 652 to 1326 machines in 6 to 11 minutes. The seventh did not end within 40 minutes |
| Three words | found, proved and healed in 6 of 7 runs, with 698 to 1687 machines in 6 to 20 minutes. The seventh did not end within 40 minutes |

Five runs of each are in [53206067648](https://github.com/koushikch17/splinter/actions/runs/53206067648) and two in [53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198), all with the search as it is now. Easy faults are found as fast as before: 75 machines each for two faults in Redis, and 103 for Envoy, in the second of these runs.

Before its last change, three words were found in only 2 of the 6 runs that had their full 40 minutes ([53092659621](https://github.com/koushikch17/splinter/actions/runs/53092659621), [53097076442](https://github.com/koushikch17/splinter/actions/runs/53097076442), [53101724143](https://github.com/koushikch17/splinter/actions/runs/53101724143), [53194031623](https://github.com/koushikch17/splinter/actions/runs/53194031623)). The search had left out every word of a group that killed its machine together, though most of them kill nothing alone. Now only what a page does alone counts, before the sets are made larger.

Not solved by the search: `redis-stopped`. It gives up after 2000 machines ([53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198)). A cure exists, but we made it by hand, knowing Linux and where to look ([`search/stopped_redis.py`](search/stopped_redis.py)). On our own server it cured 4 of 4 copies in each of two runs, and the same words stopped 4 of 4 healthy ones each time.

- **Seven healthy words wake Redis:** the thread's state, its entry in the list of who waits for a client, and the two ends of that list. The thread stays where the signal put it to sleep. Once it is woken, Linux finds no signal left and lets it go on.
- **Seven are not enough.** Redis serves again, but Linux still has the thread down as stopped and does not wake it for a new stop signal. With an eighth word it stops and goes on when told. Two more take back that the whole program is stopped. We healed the running machine with all ten.
- **Our earlier set hung the machine** because it took over the whole stack of a waiting thread. On that stack lies a timer that Linux's timers no longer know. Taking it out damaged them, and Linux warned of that. With the timer switched off by hand it still hung, and we did not find out why.
- **Why the search misses it:** the list without the entry kills the machine, and the entry lies on a page with many other words that kill a thread once it is woken. So neither small groups nor large sets show a cure.

Known limits:

- Each further word makes it less likely that one set holds them all. One run in seven took longer than 40 minutes, with two words and with three.
- A cure that works only now and then is still taken, and then refused by the proof. That is what happens with `save-failed-once`.

## Proof on new servers

Every round starts new GitHub servers that have never seen the bug. Ten of them each make their own machine, search on their own, try 100 other words and break and heal the running machine 100 times. Twelve more each get one planted fault, and the search is not told which. [Round 7](proof/results/round-7.md) ([53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486)):

| | |
|---|---|
| Envoy 50320 found, proved and healed | 10 of 10 servers |
| Live heals | 1000 of 1000, held for 0.6 ms at the median and 1.1 ms at most |
| The client that stayed connected | answered 1000 of 1000 times |
| Other words, each alone in a sick machine | cured 0 of 1000 |
| Planted faults | 8 healed, 3 refused, 1 not solved. With the search as it is now: 10, 1 and 1 ([53232659372](https://github.com/koushikch17/splinter/actions/runs/53232659372)) |

"Refused" means that words were found but the proof did not hold: they cured, but the sick value did not break a healthy machine, or they did not cure every time. Then the running machine is not touched.

Two rounds before gave the same for Envoy and for the eight healed faults: [round 5](proof/results/round-5.md) ([53083318457](https://github.com/koushikch17/splinter/actions/runs/53083318457)), and round 6 ([53194031629](https://github.com/koushikch17/splinter/actions/runs/53194031629)).

What the rounds before taught us:

- In round 1 ([53070747885](https://github.com/koushikch17/splinter/actions/runs/53070747885)) one of the ten searches never found the word. It tried about 7000 machines in an hour. It had put the group with the cure aside because it stayed sick.
- Round 4 ([53081185862](https://github.com/koushikch17/splinter/actions/runs/53081185862)) lost one the same way, after a change that put more words into the first round.
- So the order of the search was made on these same bugs. Other bugs may take longer.

Known limits:

- A cure that needs words from different groups is often missed: every group stays sick alone, and they must be found together.
- A copy whose Linux crashed is started again by virtax and looks healthy. Our first version could count that as a cure. Now a machine that started again is void. We tell it by the address where Linux put its first program.

### Names

When the words are found, `splinter find` asks a copy of the sick machine whose they are ([`mixed/names.py`](mixed/names.py)). It looks up which program uses that page of memory and what the address is for, and reads the word through the program to make sure. For a variable in the program's file it gives the variable:

Examples, from [53092196023](https://github.com/koushikch17/splinter/actions/runs/53092196023):

| Found in | Name in the certificate |
|---|---|
| too-few-clients | `redis-server (pid 8): server+0x1320` |
| became-a-replica | `redis-server (pid 8): server+0x1240` |
| password-asked | `redis-server (pid 9), memory of its own at 0x7f7b2441b3a0` |
| no-ports-left | `Linux: init_net+0x500` |
| no-open-files-left | `Linux, one of its small objects (slab)` |
| Envoy issue 50320 | `envoy (pid 10), memory of its own at 0x30c8ff8e3720` |

A word that cannot be told keeps an empty name. The names are not part of the proof. `mixed/test_names.py` compares a name with the address that Redis itself tells.

### Machines with more processors

The tests above use machines with one processor. `--cpus` gives them more, for `envoy/test_envoy.py` and `faults/try_fault.py`. On GitHub's servers, which have 4 processors, with fewer copies at once:

| Test | 2 processors | 4 processors |
|---|---|---|
| Envoy 50320, four runs: machines tried by the search | 111 to 150 | 150 to 168 |
| The healthy value cures, the sick value breaks | 8 of 8 and 8 of 8, each time | 8 of 8 and 8 of 8, each time |
| Broken and healed while it runs | 20 of 20, held for 0.7 ms at the median and 1.1 at most | 20 of 20, 0.9 ms and 1.5 ms |
| Other words, each alone in a sick machine | cured 0 of 20 | cured 0 of 20 |
| Redis: too few clients, no memory left, password asked | 3 of 3 found, proved and healed | 3 of 3 |

These are four runs of Envoy ([53091697003](https://github.com/koushikch17/splinter/actions/runs/53091697003), [53099076798](https://github.com/koushikch17/splinter/actions/runs/53099076798), [53194031556](https://github.com/koushikch17/splinter/actions/runs/53194031556), [53213161204](https://github.com/koushikch17/splinter/actions/runs/53213161204)) and one of each fault (the first of these runs), so they show that it works and not how often. The 20 heals and the 20 other words are from the first run. Envoy itself ran with one worker thread.

## Mixed machines

virtax starts a machine from a point (a snapshot with memory) on a copy of the point's disk. Before the machine is made, `mixed/splinter_mix.py` writes a file named by that disk to `/run/virtax/mix`. The monitor reads it and puts the bytes in before any processor runs. A file that cannot be followed whole stops the start.

`mixed/test_mixed.py` plants one value, saves the machine with it and without it, and swaps it. Result on our server ([log](mixed/results/planted-value.txt)):

| Machine | Result |
|---|---|
| Healthy, nothing put in | healthy 8 of 8 |
| Sick, nothing put in | sick 8 of 8 |
| Sick with the healthy word | healthy 8 of 8 |
| Healthy with the sick word | sick 8 of 8 |
| Sick with one other word | never cured, 0 of 8 |

24 mixed machines started and ended in 7.6 seconds, 8 at once. Our server is itself a virtual machine inside another one, so these times are not a benchmark.

### The runner for the search

`mixed/virtax_runner.py` lets a search ask about mixed machines without knowing virtax. `pair` writes what differs between two points to a JSON file. `run` reads one question a line and answers `healthy`, `sick` or `void`:

```bash
sudo -E env PATH=$PATH python3 mixed/virtax_runner.py pair --healthy POINT --sick POINT --case NAME --out pair.json
sudo -E env PATH=$PATH python3 mixed/virtax_runner.py run --healthy POINT --sick POINT --health mixed/health_planted.py
{"ready": true, "parallel": 4, "values": true}
{"id":7,"base":"sick","take":[[4104,8]]}                      <- asked: the sick machine with 8 bytes of the healthy one
{"id": 7, "outcome": "healthy", "why": "", "ms": 1410}
```

- The health check is a Python file with `check(copy, limit)`. `mixed/health_planted.py` and `envoy/health_envoy.py` are examples.
- It does not start unless a plain copy of the healthy point is healthy and one of the sick point is sick.
- A late check, a kernel oops or a machine that stopped is `void`.
- When it is stopped it removes its machines, disks and files. After a `kill -9` the next runner does it.
- Both memories are kept in `/var/tmp/splinter-memory`, about 1 GB for a pair of 512 MiB machines, until you delete them.

`mixed/test_virtax_runner.py` tests all this in about 90 seconds ([log](mixed/results/runner.txt)). Our server starts and judges 1.0 mixed machines a second at 2 at once and 1.3 at 6.

Known limits:

- Putting in every page that differs is not a safe check. With one pair of points the machine ran 4 of 4 times, with another it hung 4 of 4 times. The processors and devices still have the state of the other point, which may be why.
- A single wrong word can leave a machine that never answers. Such a machine counts as void, not as sick.

## Heal

`vx machine heal` is a new command. It goes through a control node and the machine's worker to the monitor that runs the machine, and needs a valid API key like every other command:

```bash
vx machine heal MACHINE 0x1b8d2720:ffffffffffffffff:0000000000000000 --undo undo.json
vx machine heal MACHINE --words undo.json     # takes it back
```

It takes up to 64 words, each with its address, the value it should hold now and the value to write. The monitor pauses the machine, compares every word, and writes all of them or none. Then the machine goes on. The answer names the words that differed, or gives the words that undo the heal.

`heal/test_heal.py` sends it to a running machine that writes to its disk all the time. It needs `protobuf-compiler`, `python3-protobuf` and `python3-grpcio`:

```bash
sudo -E env PATH=$PATH python3 heal/test_heal.py
```

Result on our server ([log](heal/results/running-machine.txt)):

- The sick machine was healed while it ran, made sick again with the undo, and healed again.
- 200 heals in a row held the machine for 1.6 ms each at the median and 6.9 ms at the longest.
- No restart, no missed count, and every check of the disk was good.
- An order with one wrong value, a bad address or more than 64 words changed nothing.
- A point captured after the heal holds the healed value, and a machine started from it runs healed.
- With the storage server stopped, the heal was done, the lost disk was named and the machine stayed paused. When storage came back, virtax let it run again.

### Practise first

`heal/safe_heal.py` heals a machine only after the same heal has cured a fresh copy of it:

```bash
sudo -E env PATH=$PATH python3 heal/safe_heal.py MACHINE --words order.json --health envoy/health_envoy.py
```

1. It captures the machine as it is now and starts a copy. The copy must be sick.
2. It heals the copy with `vx machine heal`. The copy must become healthy, and still be healthy 3 seconds later.
3. It heals the machine. If a word has changed since step 1, nothing is written, and it begins again with a new copy, 3 times at most.
4. If the machine is not healthy then, the heal is taken back.

`heal/test_safe_heal.py` tests this in about a minute ([log](heal/results/safe-heal.txt)): a wrong cure never reaches the machine, a word that changes once is healed on the second try, and one that always changes is left alone.

Known limits:

- The copy of a machine with a network card gets an empty network of its own, and egress `none`. So it cannot reach the machine's neighbours or the world, and a bug or a health check that needs them does not work in it. `--net` puts it on a network you name. On the real one it talks to the neighbours as if it were the machine.
- When a word has changed since the search, the value written is still the one the search found. The practice shows that it cures. It does not show that it is the exact value the program would have had.
- If the program was restarted since the search, its memory is elsewhere. The practice then fails and the machine is left alone: search again.
- The copy is watched for seconds, not for hours.

A machine that is moving to another server is refused. That case, and clusters of more than one server, are not tested.

## Licenses

| What | License |
|---|---|
| Our own programs and tests: everything that is not named below | [MIT](LICENSE), Copyright (c) 2026 Team V |
| Everything in `module/` | [GPL-2.0-only](module/LICENSE), as virtax's kernel module, with which it is built |
| [`virtax/patches/`](virtax/patches/LICENSE), which changes virtax | virtax's own: [Apache-2.0](virtax/patches/LICENSES/Apache-2.0.txt) for the `vx` command and the API, and [PolyForm Noncommercial 1.0.0](virtax/patches/LICENSES/PolyForm-Noncommercial-1.0.0.md) with the [Virtax Small Company Exception](virtax/patches/LICENSES/LicenseRef-Virtax-Small-Company-Exception.md) for the rest |

For `virtax/patches/`: Required Notice: Copyright (c) 2026 Azin Tech Operating Company B.V.

On the [`try-it`](https://github.com/koushikch17/splinter/tree/try-it) branch, `try/v86` and `try/linux` are not ours and keep their own licences, listed in [`try/SOURCES.txt`](https://github.com/koushikch17/splinter/blob/try-it/try/SOURCES.txt).
