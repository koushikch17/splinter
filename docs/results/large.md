# Larger machines

Envoy's fault ([issue 50320](../bugs.md)) in machines of 512 MiB to 4 GB whose memory is really used. One search for each pair of points. In seven of eight tries it was found, proved and healed. The largest was one machine of 4 GB, and its search took 14 minutes. The eighth, also 4 GB, failed before its search began.

Each row is a new GitHub server with 4 processors and 15.6 GiB.

| Memory | Filled with values | Changed between the points | Words that differ | Copies at once | Machines tried | Search and proof | Disk for both memories | Healed in | Held still | Run |
|---|---|---|---|---|---|---|---|---|---|---|
| 512 MiB | 0 MiB | 0 MiB | 167,249 | 2 | 124 | 41.4 s | 491 MiB | 9.0 s | 0.6 ms | A |
| 1 GB | 511 MiB | 7 MiB | 1,965,632 | 2 | 157 | 69.5 s | 1,558 MiB | 9.8 s | 0.9 ms | B |
| 2 GB | 1,535 MiB | 15 MiB | 3,014,273 | 2 | 124 | 79.2 s | 3,654 MiB | 10.9 s | 0.7 ms | A |
| 2 GB | 1,535 MiB | 15 MiB | 3,016,489 | 2 | 117 | 62.9 s | 3,655 MiB | 11.0 s | 0.7 ms | B |
| 2 GB | 1,535 MiB | 15 MiB | 3,025,527 | 2 | 141 | 92.7 s | 3,655 MiB | 10.7 s | 0.6 ms | B |
| 2 GB | 1,535 MiB | 15 MiB | 3,008,460 | 2 | 129 | 64.9 s | 3,659 MiB | 10.2 s | 1.3 ms | B |
| 4 GB | 3,582 MiB | 31 MiB | 5,124,334 | 2 asked for | **none: failed** | did not start | 7,856 MiB | not healed | | A |
| 4 GB | 3,582 MiB | 31 MiB | 5,235,277 | 1 | 1,177 | **856.6 s** | 7,852 MiB | 13.2 s | 0.7 ms | B |

A is run [53280778973](https://github.com/koushikch17/splinter/actions/runs/53280778973), red because of its 4 GB job. B is run [53283185916](https://github.com/koushikch17/splinter/actions/runs/53283185916), green.

In each of the seven: one word was found. Its healthy value cured the sick machine 8 of 8 times, its sick value broke a healthy one 8 of 8 times, and other words cured 0 of 8. `splinter heal` healed the running machine with its waits as they are. Then the client that had been connected all along still was, no program had been started again, and in six of the seven all values that fill the machine were as before the heal. The seventh is the machine of 512 MiB: it was not filled, so there was nothing to compare.

**Why the first 4 GB failed:** virtax had no room for the second copy, so no word was tried. Its answer: "worker-0 has given 12.0 GiB (4.0 GiB of it the memory of the points its machines start from) of the 15.6 GiB it may give (15.6 GiB times 1) and the machine needs 4.0 GiB". The test had asked for two copies at once. Since then it works out first how many fit.

**Why the 4 GB search was so much longer:** mostly because it tried more machines, 1,177 against 117 to 157. A single machine took about as long as at 2 GB: 0.58 s at the median, against 0.46 to 0.59 s.

- The search tries the pages in the order of their addresses. In the smaller machines the word lay near 190 MiB, and the first round came to it after 81 to 119 machines. In the 4 GB machine it lay above 4 GiB, near the end, and the first round came to it after 1,142 machines, of 1,487 groups. The logs do not say why it lay there.
- One copy at a time instead of two had less part in it. The first round took 0.72 s for each machine tried, against 0.61 to 0.79 s at 2 GB with two at once. We did not try 4 GB with two at once, so we do not know what a second copy would save.

One server is no series. Another 4 GB machine can take less time, or more.

## What fits

virtax counts each machine with its whole memory, copies too, and the memory of the points once. So the search needs the memory of the machine three times with one copy at once, and once more for each further copy.

| Memory | One copy at once | Two copies at once |
|---|---|---|
| 2 GB | 6 GB | 8 GB |
| 4 GB | 12 GB | 16 GB |
| 8 GB | 24 GB | 32 GB |

That is on a server that puts no memory away and has virtax's own setting for it (overcommit 1). The table is worked out from the answer above and virtax's source. The test adds a sixteenth of the machine's memory for what changes, and also looks at what is free.

## What is done

`proof/large.py` fills Redis, which runs beside Envoy, with random values of almost 1 MiB. It takes the healthy point, writes 1/128 of the memory anew, sets off the bug and takes the sick point. "Changed" counts these values only. Linux and the programs change more, and "words that differ" counts all of it. Then it searches, proves, heals the running machine, and compares all values that fill it with what they were before the heal.

`proof/large-server.sh` does this for 4 GB, and then for 8 GB, on a server with more memory. It has not run.

## What it does not show

- **`splinter find` as it is reads both memories whole and was not used above 512 MiB; the test gives the same runner and search the memories as files.**
- virtax writes a copy's memory to `/run`, which Linux limits to a part of the server's memory. The test makes `/run` larger when it is too small, and puts it back at the end, also after a failure. On these servers it had 3,195 MiB free, so this was needed for 4 GB only. `splinter` does not do it, so on such a server `splinter find` and `splinter heal` can fail for a machine that is larger than that.
- **Not tried:** machines above 4 GB, data of another program than Redis, a fault in another program than Envoy, and more than one fault at a time.
- 512 MiB, 1 GB and 4 GB were searched once each, 2 GB four times. The values that fill the machine are made up.
- The more changes between the points, the more there is to search. Here it was 1/128 of the memory. A machine in which more changes can take longer.
