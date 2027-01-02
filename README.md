# Splinter

Team V's entry for the virtax holiday hackathon.

Splinter repairs a virtax server while its machines run. It has three parts:

| Part | What goes wrong | What it does |
|---|---|---|
| **1. Heal a stuck program**: [`splinter`](#part-1-heal-a-stuck-program) | A few bytes in a machine's memory are wrong. All programs still run, and nobody is served | Finds those bytes, proves that they are the ones, and writes the right values into the running machine |
| **2. Rebuild failed memory**: [`module/repair`](module/repair) | A page of memory fails that many machines share | virtax's kernel module keeps spare pages, rebuilds the failed one and puts it back under the machines |
| **3. Replace the module's code**: [`module/live`](module/live) | virtax's kernel module needs new code, and virtax's own way needs a server without machines | Swaps the code under running machines, tries it on one machine first, and brings the old code back by itself when it sees a wrong page |

Part 1 works alone. Parts 2 and 3 are two separate modules for now: each takes the place of virtax's own `virtax_host`, so only one of them can be loaded at a time.

## Try it

**Without a server:**

- Open [`judge/page/index.html`](judge/page/index.html) in a browser, and look for the wrong word yourself in recorded copies of the real machines.
- `python3 search/test_search.py` tests the search without machines, in about a minute.

**With a server.** You need one you can spare: x86-64 with `/dev/kvm`, 16 GB of memory, 60 GB of free disk and passwordless sudo. Use **Ubuntu 26.04**. All our tests on GitHub run on it, and its kernel is new enough. Ubuntu 24.04 needs another kernel first, 6.17 or later (`linux-generic-hwe-24.04`). Parts 2 and 3 need Secure Boot to be off, as our modules are not signed.

```bash
setup/build.sh              # builds virtax with our patches: 13 minutes on 8 processors
setup/install.sh            # installs it as system services. ENDS the machines that run on this server
. ~/splinter.env
```

Part 1: a real bug of Envoy, found, proved and healed in one command. It takes 2 to 5 minutes:

```bash
sudo -E env PATH=$PATH ./splinter demo
```

Part 2: one page fails under five machines, without the repair and with it. About a minute. **`load.sh` ends every machine on the server**, and a fault in a kernel module can crash it:

```bash
module/repair/build.sh ~/repair && module/repair/load.sh ~/repair
proof/run.sh module/repair/demo.py
proof/run.sh module/repair/status.py      # what is protected and what was repaired
```

Part 3: the code is swapped again and again under a machine in use, then wrong code is tried. **`load.sh` ends every machine here too**:

```bash
module/live/build.sh ~/live && module/live/load.sh ~/live
proof/run.sh module/live/test_swap.py ~/live
proof/run.sh module/live/test_trial.py ~/live
```

Loading one module takes the other out. Neither is installed for good: after a restart of the server virtax's own module is back.

## What is proved, and where

All of this ran on new GitHub servers, unless it says "our server". Each number has its run.

| What | Result | Look at |
|---|---|---|
| **Part 1** | | |
| Envoy issue 50320, a real bug | Found, proved and healed on 10 of 10 servers; 1000 of 1000 heals of running machines; 0 of 1000 other words cured | [53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486), [round 7](proof/results/round-7.md), [`envoy/`](envoy) |
| virtax issue 3139, a real bug in virtax's own network program | Found, proved and healed on 6 of 6 servers, and on 6 of 6 once more | [53213161204](https://github.com/koushikch17/splinter/actions/runs/53213161204), [53194031556](https://github.com/koushikch17/splinter/actions/runs/53194031556), [`speaker/`](speaker) |
| nginx's `limit_conn` after a worker died, a third real program | Found, proved and healed on 6 of 6 servers, with a health check that we had to [make stricter](#a-third-bug-nginxs-limit_conn-after-a-worker-died) | [53218300841](https://github.com/koushikch17/splinter/actions/runs/53218300841), [53218853549](https://github.com/koushikch17/splinter/actions/runs/53218853549), [`nginx/`](nginx) |
| Two and three wrong words that only cure together, planted by us | Two words: found, proved and healed in 6 of 7 runs. Three words: in 6 of 7 | [53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198), [53206067648](https://github.com/koushikch17/splinter/actions/runs/53206067648), [below](#words-that-only-cure-together) |
| Twelve other faults, planted in Redis | 10 healed, 1 refused because the proof did not hold, 1 not solved. Two of the ten were refused until the search [proved such words together](#words-that-only-cure-together) | [53232659372](https://github.com/koushikch17/splinter/actions/runs/53232659372), one server for each fault, [`faults/`](faults) |
| The heal cut off at each of its steps, on our server | 860 cuts. 678 left the monitor alive, and none of these left a mix of old and new words. In the other 182 the monitor was killed, and the machine ended with it | records in [`judge/cut/results`](judge/cut/results), [`judge/`](judge) |
| A second program works the results out again from the raw records | It notices 29 kinds of changes in each of two records, and misses 6 known ones | [`judge/`](judge) |
| **Part 2** | | |
| Shared pages fail while points are taken, machines start and go, layers are merged and memory is put away | 193,201 failures on 9 servers, each rebuilt. Every file was right in every machine afterwards | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `test_moments.py` |
| Seven machines share three layers | 1,800 of 1,800 failed pages rebuilt, and right in each machine that uses them | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `test_layers.py` |
| A page that cannot be rebuilt | It is given to nobody, and a wrong one is never used. The server goes on when a second page cannot be read | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `test_refuses.py`, `test_reads.py` |
| What it costs | 6.3 % more memory for a full layer. A rebuild took 93 to 116 microseconds at the end of the demo | [53208684029](https://github.com/koushikch17/splinter/actions/runs/53208684029), `demo.py` |
| **Part 3** | | |
| The code is swapped under a machine in use | 6,006 of 6,006 swaps ended well on 6 servers. No wrong byte, the same machine in the same process | [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969), `test_swap.py` |
| Code with planted faults on trial | 15 of 15 faults stopped. 14 of them did harm with our check switched off | [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969), `test_trial.py` |
| A whole update in one command, also to the code of virtax 0.1.30, and updates under heavy load | 36 of 36 servers | [53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576), `test_update.py`, `test_hard.py` |

Run [53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969) is red as a whole: 94 of its 102 servers passed. What failed there was mended and ran again in [53204532576](https://github.com/koushikch17/splinter/actions/runs/53204532576); [its README](module/live/README.md#what-failed-on-the-way) tells what it was.

The memory failures of part 2 are simulated: Linux is told that a page failed, and the page is overwritten, so that the old content cannot help.

## Part 1: heal a stuck program

A server can be stuck while all its programs still run, because a few bytes in its memory are wrong. A restart cures it, but drops every connection and everything that was only in memory. Splinter finds those bytes, proves that they are the ones, and writes the right values into the running machine.

It needs two snapshots with memory (virtax calls them points) of the same machine, one from when it was healthy and one from now, and a health check. It is not told what the bug is.

1. **Mix.** Start a copy of the sick machine with some of its memory from the healthy one.
2. **Search.** Try smaller and smaller pieces until only the bytes that matter are left.
3. **Check both ways.** The healthy bytes must cure the sick machine, and the sick bytes must break the healthy one.
4. **Heal.** Cure a fresh copy first. Then pause the running machine for a moment, compare and write those bytes, and let it go on.

**An example.** Envoy 1.40.0 has a real bug ([issue 50320](#a-real-bug-envoy-issue-50320)): its count of connections can fall below zero, and then it lets nobody in. On our server the healthy and the sick memory differed in 169157 words. Splinter tried 361 copies and found one word, `ffffffffffffffff` where the healthy machine has `1` ([log](envoy/results/found-and-healed.txt)). That value cured 8 of 8 sick copies, and broke 8 of 8 healthy ones. The running machine was healed in a pause of 1.2 ms. Its client stayed connected and no program was restarted.

This repairs the machine's state. It does not fix the bug that caused it.

The hard part is the search. Most mixed machines die, because the healthy memory holds addresses that mean something else in the sick one. [How it gets around that](#the-search).

For your own machine, with a point from when it was healthy, one from now, and a health check:

```bash
sudo -E env PATH=$PATH ./splinter find HEALTHY SICK --health CHECK.py     # writes certificate.json
sudo -E env PATH=$PATH ./splinter heal MACHINE --health CHECK.py          # practises on a copy first
```

## Parts 2 and 3: virtax's kernel module

`virtax_host` is the module that answers when a machine touches its memory. Machines that come from one point share pages through it.

- **Part 2** keeps one spare page for every 16 shared pages, and a checksum for each. When a page fails, it is rebuilt from the others, checked, and put in its place in every machine. What cannot be rebuilt is given to nobody. How it works, and its limits: [`module/repair/README.md`](module/repair/README.md).
- **Part 3** splits the module. A small part stays and keeps the records; the code that works on them can be replaced. New code first has an exam on memory of no machine, then it gets one machine, then all. Meanwhile each page it hands out is looked at. How it works, the tests that broke it and its limits: [`module/live/README.md`](module/live/README.md).
- [`module/first`](module/first) holds the small tests that both grew out of.

## What is new

Everything in this repository was made during the hackathon (21 December 2026 to 2 January 2027). Its first commit is from 30 December 2026.

It builds on virtax at the commit in [`virtax/COMMIT`](virtax/COMMIT). We changed it in two places:

- **Its programs**, in four patches in [`virtax/patches`](virtax/patches). The monitor can start a machine from a point with some of its memory from elsewhere. And there is a new order, `vx machine heal`, that goes from the command through the control node and the worker to the monitor and changes words in a running machine. Part 1 needs these.
- **Its kernel module**, in `module/`. Our scripts take virtax's source and add to it when they build. Parts 2 and 3 are this.

What was there before, and is not ours:

- virtax: points, copies of disks and machines, the module's own code, and everything else we do not touch.
- Envoy, Redis, nginx and FRR, which run in the test machines as they were released.
- The idea of halving a difference until only what matters is left: delta debugging, by Andreas Zeller.
- Spare pages made with XOR, and checksums: the idea of RAID.
- Replacing a module that looks after the memory of machines: [Vmem](https://arxiv.org/abs/2511.09961) and [Taiji](https://arxiv.org/abs/2511.09936) do it in other systems. We took no code from them.
- The report of virtax issue 3139, by LSUDOKO.

**The closest other entry to part 1** is [Placebo](https://github.com/nsatoshie-afk/placebo). It also tries cures on copies, keeps an untreated copy beside them, and then treats the running machine. Its cures are actions: nudge a program, empty a pipe, cut a connection, end a program. It needs no healthy point and no change to virtax, and it frees programs that wait for each other. Splinter's cures are values in memory. It needs a healthy point and our patches, and it can repair a wrong number in a program that must go on running, such as Envoy's count. Ending Envoy cures that too, but drops its clients.

## Limits

For all parts:

- All our servers were virtual machines themselves: GitHub's runners and one server of our own. We did not run it on bare metal.
- Clusters of more than one server are not tested.

Part 1:

- A machine that is moving to another server is refused.
- It needs a point from when the machine was healthy, of the same start of its Linux.
- Of twelve planted faults one was refused and one was not solved. All three real bugs and eight of the ten healed faults needed one word, the other two needed two.
- Cures of several words were only tried with words that we planted. Two were found in 6 of 7 runs, and so were three.
- The largest machine we tried had 512 MiB of memory and 4 processors.
- A cure is only as good as the health check. Nobody looks at what the check does not ask. [nginx showed us](#a-third-bug-nginxs-limit_conn-after-a-worker-died) twice what that means.
- The order of the search was made on these same bugs. Other bugs may take longer, or not be found.

Part 2 (all of them in [its README](module/repair/README.md#how-it-works)):

- It was never tried on a broken chip.
- Memory that one machine wrote for itself is not covered. A new layer has no spares for about a second.
- Two lost pages in one group of 16, and a page under more than 256 machines, are refused.

Part 3 (all of them in [its README](module/live/README.md#what-it-cannot-do)):

- It replaces code, not records. New code whose records differ is refused.
- The check looks at pages. It does not see everything that bad code can do: code that was wrong once in 100,000 faults was kept 6 of 12 times ([53197645969](https://github.com/koushikch17/splinter/actions/runs/53197645969)).
- Going back brings the old code back. What bad code wrote elsewhere stays.
- After code that hangs, no other swap can start before the server is started again.

## Files

| Path | What |
|---|---|
| `virtax/COMMIT` | The virtax commit our changes go on |
| `virtax/patches/` | Our changes to virtax, in order, each with its tests |
| `splinter` | The command of part 1: `find`, `heal` and `demo` |
| `module/repair/` | Part 2: failed shared memory is rebuilt under running machines |
| `module/live/` | Part 3: the code of virtax's module is replaced under running machines |
| `module/first/` | The small tests that parts 2 and 3 grew out of |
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
| The client connected since before the bug | still connected, and `1` is right: it is the one client |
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
| The connected client, and nginx's processes | never cut off, none restarted |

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

Two words can also be wrong at once where either healthy one is enough to cure. Then neither breaks a healthy machine alone, and both are left out. So `splinter find` also proves the words that were left out together, up to 16 of them. It takes out every word without which the proof still holds both ways. What is left counts only when each word cures alone every time, and when a healthy machine stays healthy every time that one of them is missing. The certificate then says so. Two planted faults in Redis that were refused before have such words. `set-not-allowed` was found, proved and healed on 4 of 4 new servers, with 278 to 315 machines, and `clients-paused` on 2 of 2, with 177 and 183 ([53231823474](https://github.com/koushikch17/splinter/actions/runs/53231823474), [53232659372](https://github.com/koushikch17/splinter/actions/runs/53232659372)). Before, each was refused after some 1600 machines. Only `splinter find` does this. The tests of Envoy, nginx and the speaker call the search without it.

`search/test_two_words.py` plants a fault in two files of one machine. Both words must be right again. On new GitHub servers:

| | |
|---|---|
| Two words | found, proved both ways and healed in 6 of 7 runs, with 652 to 1326 machines in 6 to 11 minutes. The seventh did not end within 40 minutes |
| Three words | found, proved and healed in 6 of 7 runs, with 698 to 1687 machines in 6 to 20 minutes. The seventh did not end within 40 minutes |

Five runs of each are in [53206067648](https://github.com/koushikch17/splinter/actions/runs/53206067648) and two in [53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198), all with the search as it is now. Easy faults are found as fast as before: 75 machines each for two faults in Redis, and 103 for Envoy, in the second of these runs.

Before its last change, three words were found in only 2 of the 6 runs that had their full 40 minutes ([53092659621](https://github.com/koushikch17/splinter/actions/runs/53092659621), [53097076442](https://github.com/koushikch17/splinter/actions/runs/53097076442), [53101724143](https://github.com/koushikch17/splinter/actions/runs/53101724143), [53194031623](https://github.com/koushikch17/splinter/actions/runs/53194031623)). The search had left out every word of a group that killed its machine together, though most of them kill nothing alone. Now only what a page does alone counts, before the sets are made larger.

Not solved: `redis-stopped`. The search gives up after 2000 machines ([53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198)). A stopped program sleeps in another place inside Linux than one that waits for a client. We took the healthy words of that place by hand, knowing where to look: with the thread's record and its stack, the program stayed asleep. With the list that wakes it as well, the machine hung, 4 of 4 times on each of 5 servers (the last two: [53094495502](https://github.com/koushikch17/splinter/actions/runs/53094495502), [53097076442](https://github.com/koushikch17/splinter/actions/runs/53097076442)). So we know of no set of healthy words that cures it, and did not show that there is none.

Known limits:

- Each further word makes it less likely that one set holds them all. One run in seven took longer than 40 minutes, with two words and with three.
- A cure that works only now and then is still taken, and then refused by the proof. That is what happens with `save-failed-once`.

## Proof on new servers

Every round starts new GitHub servers that have never seen the bug. Ten of them each make their own machine, search on their own, try 100 other words and break and heal the running machine 100 times. Twelve more each get one planted fault, and the search is not told which. [Round 7](proof/results/round-7.md), with the search as it is now ([53213161486](https://github.com/koushikch17/splinter/actions/runs/53213161486)):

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

- The copy has no network unless you give it one with `--net`, so that it cannot reach anybody. A bug that needs the network may not show in it.
- When a word has changed since the search, the value written is still the one the search found. The practice shows that it cures. It does not show that it is the exact value the program would have had.
- If the program was restarted since the search, its memory is elsewhere. The practice then fails and the machine is left alone: search again.
- The copy is watched for seconds, not for hours.

A machine that is moving to another server is refused. That case, and clusters of more than one server, are not tested.

## Licenses

The files in `virtax/patches` change virtax and stay under virtax's own licenses.
