# Faults we planted in a program the search never saw

Every fault in [docs/bugs.md](../bugs.md) was known to us while the order of the search was made. This test asks what the same search does with another program, and with faults that a seed draws, so that nobody chose them. The program is memcached. It is a close cousin of Redis, which the search was tried on often: both keep values in memory for clients. So this is a new program, but not a very different one.

**State: the sealed run was made once and is complete ([53279044613](https://github.com/koushikch17/splinter/actions/runs/53279044613)). Of 8 servers, 3 healed their fault, 4 did not solve it, and 1 drew no valid fault.** The [result](#result) is at the end.

## The rules

One commit holds the program, the health check, the draw and these rules. It is made once and not changed afterwards.

**Before the run**

1. The program is memcached 1.6.45 from its own image, in a machine with 1 processor and 256 MB of memory. `splinter find` is not run on it before the sealed run. `search/`, `mixed/`, `faults/`, `heal/` and `splinter` are not changed for it.
2. The health check (`memcached/machine/tool check`) is strict. Four new clients at once must get the exact answers to 15 orders each: store, read, count, delete, a value that has expired, a value of 5,000 bytes, one that is too large, and one stored at the start. A client connected since the start must be served. Then more clients come until one is refused, so a limit that is switched off is not healthy.
3. A smoke run before that commit only starts the machine and tries the health check: on a healthy memcached, and on one that refuses clients, lost its values, has its limit of clients switched off (its limit of open files, also 60, then leaves the next client without an answer, and the check calls that sick), is stopped or is gone. No fault is drawn and nothing is searched there. The first smoke run was red on 2 of 2 servers ([53275664341](https://github.com/koushikch17/splinter/actions/runs/53275664341)): our check announced a value that is too large and did not send it, and memcached holds back its answers until it has read such a value. Now the check sends it whole. The second smoke run was green on 2 of 2 servers ([53276847077](https://github.com/koushikch17/splinter/actions/runs/53276847077)).
4. The seed is the first 8 hex digits of the hash of the commit that runs.

**The faults**

5. A fault is one number of at most 4 bytes in one of memcached's own variables, overwritten while it runs. The seed shuffles all variables of its symbol table that it can write, and gives each of 8 servers other ones. Each draw takes a place in the variable and a change: 0, 1, all ones, one bit, or any number.
6. A fault is valid when a copy of the machine with it is sick at each of 7 looks in 30 seconds, and the running machine is sick a second after the fault is planted in it. Sick means that memcached runs and the health check fails. A memcached that ended is not sick.
7. The first draw of a server that passes on the copy is its fault. When none does within 10 minutes, or the running machine does not get sick, that server counts as "no valid fault". It does not draw again with another seed, stays in the table, and lowers the count.

**The search**

8. The machine is captured healthy, the fault is planted, and the machine is captured sick. `splinter find` gets these two points and the health check, with the options of `faults/try_fault.py`: 4 machines at once, 8 seconds for a check, 2000 machines at most. It is not told what was written or where.
9. The time limit for each fault is 30 minutes of search.

**What counts as what**

| Result | When |
|---|---|
| Healed | The search found words, the proof held every time, `splinter heal` healed the running machine, 10 checks in a row were healthy afterwards, and memcached was not restarted |
| Refused | Words were found, but the proof did not hold every time, or `splinter heal` did not heal the running machine with them |
| Not solved | Everything else: no words among 2000 machines, the time was over, the search ended without an answer, or the machine was not healthy after the heal |
| No valid fault | See rule 7 |

10. There is one run with 8 servers, one fault each. Every result is written here, good or bad, as counts, with the kind of the fault and of its cure: one word of 8 bytes, or several. For each server it also says how many draws were tried, how many of them were valid on the copy, and which was taken.
11. Only a crash of the test itself may be repaired. Then the same seed is used again, and it is said here. When the run is not complete by the end of its time, it is said here that it was started and not completed.

## What it cannot show

- The faults are planted. They are not bugs, and they say nothing about how often such faults happen.
- Each fault begins as one wrong number, so a cure of one word is likely to exist. Real faults may need more.
- The healthy point is taken right before the fault. An older one differs in more words.
- The draw picks among memcached's variables, not in its heap or in Linux.
- We read the list of memcached's variables while we wrote the draw.
- It is one program, on servers that are virtual machines themselves.

## Result

The sealed commit is `70880cd6df6f822406e5090a008fb7fc05f24c52`, so the seed is `70880cd6`. Its run is [53279044613](https://github.com/koushikch17/splinter/actions/runs/53279044613), with 8 of 8 servers complete. The test did not crash, and nothing was repaired or run again. This text was written after the run, in a later commit: only the state at the top and this part are new.

| | Servers |
|---|---|
| Healed | 3 |
| Refused | 0 |
| Not solved | 4 |
| No valid fault | 1 |

So 7 valid faults were drawn, and 3 of them were found, proved and healed.

| Server | Draws tried / valid / taken | Variable | Change, bytes as they lie in memory | Fault | Cure | Search | Copies tried | Result and why |
|---|---|---|---|---|---|---|---|---|
| 1 | 520 / 1 / number 518 | `primary_hashtable` | one bit: `1060faf7` to `10607af7` | one word | one word | 265 s | 623 | **Healed** |
| 2 | 212 / 1 / number 211 | `cas_id_lock` | any number: `00000000` to `4fef5c63` | one word | none | 1802 s | more than 1334 | **Not solved**: the 30 minutes were over |
| 3 | 52 / 1 / number 51 | `process_started`, its second half | any number: `00000000` to `028793f6` | one word | one word | 149 s | 367 | **Healed** |
| 4 | 292 / 1 / number 289 | `conns` | one bit: `c0b077b3` to `40b077b3` | one word | none | 1358 s | 2000 | **Not solved**: no cure among 2000 machines |
| 5 | 32 / 1 / number 30 | `hashpower` | 1: `10000000` to `01000000` | one word | one word | 251 s | 552 | **Healed** |
| 6 | 1124 / 0 / none | | | | | | | **No valid fault**: none was drawn in 10 minutes |
| 7 | 104 / 1 / number 102 | `slabs_lock` | any number: `00000000` to `998e4eb6` | one word | none | 1802 s | more than 1334 | **Not solved**: the 30 minutes were over |
| 8 | 20 / 1 / number 17 | `power_largest` | 0: `27000000` to `00000000` | one word | none | 1446 s | 2000 | **Not solved**: no cure among 2000 machines |

- Draws are tried four at a time, so a few after the one that was taken were tried too.
- The copies of a healed fault include those of the proof. A search that is stopped does not say how many it tried: 1334 is the last count in the logs of servers 2 and 7.
- For each healed fault the healthy value cured 8 of 8 sick copies, the sick value broke 8 of 8 healthy ones, and one other word cured 0 of 8. The word found was the variable that the draw had written, which the search was not told.

### What the variables are

From memcached's source:

| Variable | What it is |
|---|---|
| `primary_hashtable` | where the table of all keys lies |
| `process_started` | when memcached started. All times of expiry are counted from there |
| `hashpower` | how large the table of all keys is |
| `cas_id_lock` | the lock around the number that each stored value gets |
| `slabs_lock` | the lock around the memory for values |
| `conns` | where the list of all connections lies |
| `power_largest` | the number of the largest size class for values |

Why four were not solved is **what we think, not what the run shows**:

- **`cas_id_lock` and `slabs_lock`:** the written number makes the lock look taken by somebody who will never give it back. Threads that want it then sleep inside Linux. Putting the 0 back does not wake them, so one word may not be enough. This looks like `redis-stopped` in [the search](../search.md), which it does not solve either.
- **`conns`:** the list begins 16 places too early. Each new connection then reads and writes at wrong places, so more than this word was probably wrong when the machine was captured.
- **`power_largest`:** memcached answers that it has no memory for the value. We know of nothing else that this breaks, so we would expect that putting 39 back cures it, and that the search missed it. We do not know why, and did not try it.

The three healed ones are plain values that memcached reads anew for each order.
