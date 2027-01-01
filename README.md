# Splinter

Team V's entry for the virtax holiday hackathon.

Splinter finds the few bytes in memory that keep a machine broken, checks them both ways, and repairs the machine while it runs. It works from two snapshots of the machine: one from when it was healthy, and one from now.

1. **Mix.** Start a copy of the sick machine with some of its memory from the healthy one.
2. **Search.** Try smaller and smaller pieces until only the bytes that matter are left.
3. **Check both ways.** The healthy bytes must cure the sick machine, and the sick bytes must break the healthy one.
4. **Heal.** Pause the running machine for a moment, compare and write those bytes, and let it go on.

This repairs the machine's state. It does not fix the bug that caused it.

## What works now

| Part | State |
|---|---|
| Mixed machines on virtax | Works, tested on a real virtax |
| Compare-and-write in memory | Written, unit tests pass |
| `vx machine heal`, from the command to the running machine | Works, tested on a real virtax |
| Envoy issue 50320 on virtax | Found by a search, checked both ways, healed while it runs |
| virtax issue 3139, in virtax's own network program | Found by the same search, checked both ways, healed while it runs |
| Envoy issue 50320 in QEMU | Found and checked both ways |
| Practice on a fresh copy before the heal, and a new try when the machine changed | Works |
| One command, `splinter demo`, for the whole Envoy bug | Works, tested on new GitHub servers |
| Twelve other faults, planted in Redis | Eight healed, three refused because the proof did not hold, one not solved |

## Files

| Path | What |
|---|---|
| `virtax/COMMIT` | The virtax commit our changes go on |
| `virtax/patches/` | Our changes to virtax, in order, each with its tests |
| `splinter` | The command: `find`, `heal` and `demo` |
| `search/` | The search, and the certificate it writes |
| `faults/` | Twelve planted faults to try the search on |
| `setup/` | Builds virtax with the changes and installs it on one server |
| `mixed/` | Starts mixed machines, and tests them |
| `envoy/` | A real Envoy bug, found and healed on virtax |
| `speaker/` | A bug of virtax itself, found and healed the same way |
| `heal/` | Heals a machine after practising on a copy, and tests the `Heal` order on a running machine |
| `proof/`, `.github/` | Runs our tests on new GitHub servers |
| `qemu/` | The same questions answered with QEMU, and its results |

## Run it

You need an x86-64 server with Ubuntu 24.04, `/dev/kvm`, a kernel of 6.17 or later (`linux-generic-hwe-24.04`), 16 GB of memory, 60 GB of free disk and passwordless sudo. The first build took 13 minutes on 8 processors.

```bash
setup/build.sh
setup/install.sh
. ~/splinter.env
sudo -E env PATH=$PATH python3 mixed/test_mixed.py
```

To see the whole Envoy bug found, proved and healed:

```bash
sudo -E env PATH=$PATH ./splinter demo
```

For your own machine, with a point from when it was healthy, one from now, and a health check:

```bash
sudo -E env PATH=$PATH ./splinter find HEALTHY SICK --health CHECK.py     # writes certificate.json
sudo -E env PATH=$PATH ./splinter heal MACHINE --health CHECK.py          # practises on a copy first
```

`setup/install.sh` changes the server: it installs virtax as system services and stops the machines that run on it. Use a server you can spare.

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
- The search tried 4 pages at a time, and split first the groups that killed a program and not the machine. We added that order after a first run on this same bug, so other bugs may take longer.
- A cure is only as good as the health check. Nobody looks at what the check does not ask.

## A second bug: virtax issue 3139

[Issue 3139](https://github.com/boxd-sh/virtax/issues/3139) was reported by LSUDOKO and is fixed after virtax 0.1.28. virtax's fabric speaker learns routes from a network switch and checks that the switch is there (BFD). When the switch falls silent, the routes are taken away. When it comes back without that check, it tells its routes again, but the speaker still counts the check as failed and installs none of them.

```bash
sudo bash speaker/get-speaker.sh
sudo -E env PATH=$PATH python3 speaker/test_speaker.py     # about 5 minutes
```

One machine holds the speaker of the released 0.1.28, which we did not compile, and a switch (FRR 10.5.0) in a network namespace of its own. The health check makes the switch tell one new route and looks whether the host installs it. The search is the one used for Envoy, without a change ([log](speaker/results/found-and-healed.txt)):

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

## The search

Most copies die of old addresses, and a group that stays sick may still hide the cure: another of its words can break the program in a way that looks just as sick. So the search first tries cheap rounds that leave addresses out, each time with other neighbours. Then it takes all words, then single pages. It splits the groups that killed something last, and gives up after 4000 machines.

`search/test_search.py` tests this without any machine.

## Proof on new servers

Every round starts new GitHub servers that have never seen the bug. Ten of them each make their own machine, search on their own, try 100 other words and break and heal the running machine 100 times. Twelve more each get one planted fault, and the search is not told which. [Round 5](proof/results/round-5.md), with the search as it is now:

| | |
|---|---|
| Envoy 50320 found, proved and healed | 10 of 10 servers |
| Live heals | 1000 of 1000, held for 0.6 ms at the median and 1.5 ms at most |
| The client that stayed connected | answered 1000 of 1000 times |
| Other words, each alone in a sick machine | cured 0 of 1000 |
| Planted faults | 8 healed, 3 refused, 1 not solved |

"Refused" means that words were found but the proof did not hold: they cured, but the sick value did not break a healthy machine, or they did not cure every time. Then the running machine is not touched.

What the rounds before taught us:

- In round 1 one of the ten searches never found the word. It tried about 7000 machines in an hour. It had put the group with the cure aside because it stayed sick.
- Round 4 lost one the same way, after a change that put more words into the first round.
- So the order of the search was made on these same bugs. Other bugs may take longer.

Known limits:

- A cure that needs words from different groups is missed: every group stays sick alone.
- A copy whose Linux crashed is started again by virtax and looks healthy. Our first version could count that as a cure. Now a machine that started again is void. We tell it by the address where Linux put its first program.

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
