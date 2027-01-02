# How a stuck program is found and healed

From two snapshots of one machine to the few bytes that are wrong, and back into the running machine.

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

Not solved by the search: `redis-stopped`. It gives up after 2000 machines ([53213161198](https://github.com/koushikch17/splinter/actions/runs/53213161198)). A cure exists, but we made it by hand, knowing Linux and where to look ([`search/stopped_redis.py`](../search/stopped_redis.py)). On our own server it cured 4 of 4 copies in each of two runs, and the same words stopped 4 of 4 healthy ones each time.

- **Seven healthy words wake Redis:** the thread's state, its entry in the list of who waits for a client, and the two ends of that list. The thread stays where the signal put it to sleep. Once it is woken, Linux finds no signal left and lets it go on.
- **Seven are not enough.** Redis serves again, but Linux still has the thread down as stopped and does not wake it for a new stop signal. With an eighth word it stops and goes on when told. Two more take back that the whole program is stopped. We healed the running machine with all ten.
- **Our earlier set hung the machine** because it took over the whole stack of a waiting thread. On that stack lies a timer that Linux's timers no longer know. Taking it out damaged them, and Linux warned of that. With the timer switched off by hand it still hung, and we did not find out why.
- **Why the search misses it:** the list without the entry kills the machine, and the entry lies on a page with many other words that kill a thread once it is woken. So neither small groups nor large sets show a cure.

Known limits:

- Each further word makes it less likely that one set holds them all. One run in seven took longer than 40 minutes, with two words and with three.
- A cure that works only now and then is still taken, and then refused by the proof. That is what happens with `save-failed-once`.

## Mixed machines

virtax starts a machine from a point (a snapshot with memory) on a copy of the point's disk. Before the machine is made, `mixed/splinter_mix.py` writes a file named by that disk to `/run/virtax/mix`. The monitor reads it and puts the bytes in before any processor runs. A file that cannot be followed whole stops the start.

`mixed/test_mixed.py` plants one value, saves the machine with it and without it, and swaps it. Result on our server ([log](../mixed/results/planted-value.txt)):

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

`mixed/test_virtax_runner.py` tests all this in about 90 seconds ([log](../mixed/results/runner.txt)). Our server starts and judges 1.0 mixed machines a second at 2 at once and 1.3 at 6.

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

Result on our server ([log](../heal/results/running-machine.txt)):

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

`heal/test_safe_heal.py` tests this in about a minute ([log](../heal/results/safe-heal.txt)): a wrong cure never reaches the machine, a word that changes once is healed on the second try, and one that always changes is left alone.

Known limits:

- The copy of a machine with a network card gets an empty network of its own, and egress `none`. So it cannot reach the machine's neighbours or the world, and a bug or a health check that needs them does not work in it. `--net` puts it on a network you name. On the real one it talks to the neighbours as if it were the machine.
- When a word has changed since the search, the value written is still the one the search found. The practice shows that it cures. It does not show that it is the exact value the program would have had.
- If the program was restarted since the search, its memory is elsewhere. The practice then fails and the machine is left alone: search again.
- The copy is watched for seconds, not for hours.

A machine that is moving to another server is refused. That case, and clusters of more than one server, are not tested.

## Related work

**The closest other entry to the heal of a stuck program** is [Placebo](https://github.com/nsatoshie-afk/placebo). It also tries cures on copies, keeps an untreated copy beside them, and then treats the running machine. Its cures are actions: nudge a program, empty a pipe, cut a connection, end a program. It needs no healthy point and no change to virtax, and it frees programs that wait for each other. Splinter's cures are values in memory. It needs a healthy point and our patches, and it can repair a wrong number in a program that must go on running, such as Envoy's count. Ending Envoy cures that too, but drops its clients.
