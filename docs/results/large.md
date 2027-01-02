# Larger machines

Envoy's fault ([issue 50320](../bugs.md)) in machines of up to 4 GB whose memory is really used. One search for each pair of points. **The largest machine that was found and healed has 2 GB, and that was one run.** A machine of 4 GB has not been searched.

All in run [53280778973](https://github.com/koushikch17/splinter/actions/runs/53280778973), each on a new GitHub server with 4 processors and 15.6 GiB, two copies at once. That run is red because of its 4 GB job.

| Memory | Filled with values | Changed between the points | Words that differ | Machines tried | Search and proof | Disk for both memories | Found | Healed | Held |
|---|---|---|---|---|---|---|---|---|---|
| 512 MiB | 0 MiB | 0 MiB | 167,249 | 124 | 41.4 s | 491 MiB | yes, proved 8 of 8 both ways | in 9.0 s, waits of `splinter heal` as they are | 0.6 ms |
| 2 GB | 1,535 MiB | 15 MiB | 3,014,273 | 124 | 79.2 s | 3,654 MiB | yes, proved 8 of 8 both ways | in 10.9 s, waits of `splinter heal` as they are | 0.7 ms |
| 4 GB | 3,582 MiB | 31 MiB | 5,124,334 | 0 | did not start | 7,856 MiB | **no: failed** | no | |

**Why 4 GB failed:** virtax had no room for the second copy, so no word was tried. Its answer: "worker-0 has given 12.0 GiB (4.0 GiB of it the memory of the points its machines start from) of the 15.6 GiB it may give (15.6 GiB times 1) and the machine needs 4.0 GiB". The test had asked for two copies at once. It should have known before that they do not fit, and now it works that out first. This says nothing about the search at 4 GB, good or bad.

## What fits

virtax counts each machine with its whole memory, copies too, and the memory of the points once. So the search needs the memory of the machine three times with one copy at once, and once more for each further copy.

| Memory | One copy at once | Two copies at once |
|---|---|---|
| 2 GB | 6 GB | 8 GB |
| 4 GB | 12 GB | 16 GB |
| 8 GB | 24 GB | 32 GB |

That is on a server that puts no memory away and has virtax's own setting for it (overcommit 1). The table is worked out from the answer above and virtax's source. The test adds a sixteenth of the machine's memory for what changes, and also looks at what is free.

## What is done

`proof/large.py` fills Redis, which runs beside Envoy, with random values of almost 1 MiB. It takes the healthy point, writes 1/128 of the memory anew, sets off the bug and takes the sick point. "Changed" counts these values only. Linux and the programs change more, and "words that differ" counts all of it. Then it searches, proves, heals the running machine, and compares all values that fill it with what they were before the heal. They were the same at 2 GB.

`proof/large-server.sh` does this for 4 GB, and then for 8 GB, on a server with more memory. It has not run yet.

## What it does not show

- **`splinter find` as it is reads both memories whole and was not used above 512 MiB; the test gives the same runner and search the memories as files.**
- virtax writes a copy's memory to `/run`, which Linux limits to a part of the server's memory. The test makes `/run` larger when it is too small, and puts it back at the end, also after a failure. On these servers it had 3,195 MiB free, so this was needed for 4 GB only. `splinter` does not do it, so there `splinter find` and `splinter heal` can fail for a machine that is larger than that.
- The time of a search grows with what changed, not with the size alone. A machine of 2 GB in which more changes can take longer. Both machines here needed 124 tries. We did not look into why it was the same number, and another pair can need more.
- One fault, one program, and one run for each size so far. The values that fill the machine are made up.
