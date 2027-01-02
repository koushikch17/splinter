# Larger machines

Envoy's fault ([issue 50320](../bugs.md)) in machines of 512 MiB, 2, 4 and 8 GB whose memory is really used. One search for each pair of points.

**No run is back yet, so there are no results here.**

| Memory | Filled with values | Changed between the points | Words that differ | Machines tried | Search and proof | Disk for both memories | Found | Healed, and with which waits | Run |
|---|---|---|---|---|---|---|---|---|---|
| 512 MiB | 0 MiB | 0 MiB | | | | | | | not run |
| 2 GB | 1535 MiB | 15 MiB | | | | | | | not run |
| 4 GB | 3582 MiB | 31 MiB | | | | | | | not run |
| 8 GB | 7164 MiB | 63 MiB | | | | | | | not run |

## What is done

`proof/large.py` fills Redis, which runs beside Envoy, with random values of almost 1 MiB. It takes the healthy point, writes 1/128 of the memory anew, sets off the bug and takes the sick point. "Changed" counts these values only. Linux and the programs change more, and "words that differ" counts all of it. Then it searches, proves, heals the running machine, and compares all values that fill it with what they were before the heal.

## What it does not show

- **`splinter find` as it is reads both memories whole and was not used above 512 MiB; the test gives the same runner and search the memories as files.** At 512 MiB this test does the same. `splinter find` itself is tried at 512 MiB elsewhere, with `splinter demo`.
- virtax writes a copy's memory to `/run`, which Linux limits to a part of the server's memory. The test makes `/run` larger when it is too small, and puts it back at the end, also after a failure. `splinter` does not do this, so on such a server `splinter find` and `splinter heal` can fail for a larger machine.
- `splinter heal` is tried as it is first. When it gives up and the machine is still sick, the test uses the same code with longer waits, which `splinter` does not have. The table says which waits healed.
- The time of a search grows with what changed, not with the size alone. A machine of 4 GB in which more changes takes longer.
- One fault, one program, and one pair of points for each run. The values that fill the machine are made up.
