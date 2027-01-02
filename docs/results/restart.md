# Heal against restart, measured

Why not just restart? For this bug a restart of Envoy is much faster. What only the heal kept is the connection of the client that was there.

One machine with Envoy in front of Redis gets Envoy's real bug ([issue 50320](../bugs.md#a-real-bug-envoy-issue-50320)) again and again, and each time another way back is taken. The clock starts when the machine is known to be sick, for all ways. Nobody has to notice or decide anything. The test is [`proof/restart.py`](../../proof/restart.py).

## The numbers

Six new servers in two runs, three in each:

- [53274648403](https://github.com/koushikch17/splinter/actions/runs/53274648403), **red**: the whole machine was never stopped and started. That was a mistake in the test, not in virtax (see the end). All other ways were measured.
- [53276301380](https://github.com/koushikch17/splinter/actions/runs/53276301380), green: every way was measured on all three servers.

| Way back | Cured | Seconds until healthy | Values kept of 20 | The client's one connection |
|---|---|---|---|---|
| Search and heal | 6 of 6 | 45.2, 57.9, 47.4, 51.8, 53.1 and **366.3** | 20 | kept, 6 of 6 |
| Heal with the certificate that is there, **same process only** | 18 of 18 | 4.6 to 4.7 | 20 | kept, 18 of 18 |
| Envoy alone started again | 18 of 18 | 0.1 to 0.8 | 20, by design: Redis is another program and was not restarted | ended, 18 of 18 |
| The same certificate after that restart | 0 of 6, refused | | | kept, the machine was left sick |
| A new machine from the healthy point | 18 of 18 | 0.2 to 0.3 | 0 | ended, 18 of 18 |
| The whole machine stopped and started (second run only) | 9 of 9 | 1.4 to 1.8 | 0 | ended, 9 of 9 |

**Envoy's restart took 0.1 to 0.8 s. The heal took 45 to 366 s with the search, and 4.6 to 4.7 s without.**

Every search, one on each server:

| Run | Server | Seconds until healthy | Of it the search | Machines tried |
|---|---|---|---|---|
| 53274648403 | 1 | 45.2 | 40.6 | 141 |
| 53274648403 | 2 | 57.9 | 53.2 | 185 |
| 53274648403 | 3 | 47.4 | 42.7 | 126 |
| 53276301380 | 1 | 51.8 | 47.1 | 154 |
| 53276301380 | 2 | 53.1 | 48.4 | 166 |
| 53276301380 | 3 | **366.3** | 361.6 | 1,056 |

**A search can take six minutes, with the same bug and the same program.** On that server none of the search's first four ways to group the words gave a healthy machine, and the fifth did. On the others the first way did. Nobody knows beforehand which it will be, and six searches are too few to say how often it happens. The machine stays stuck for new clients all that time.

- The client waited 64 to 702 ms for its next answer when Envoy was restarted, as it opened a new connection at once. In a heal without a search it waited 49 to 90 ms at most, and in the six with one 227, 223, 119, 276, 120 and 100 ms. When the whole machine was started again it waited 1.4 to 1.8 s.
- The command `splinter heal` ends about 4.5 s after the machine is healthy, because it looks a second time.
- The healthy point took 1.4, 0.6 and 0.6 s, and the client waited 140, 222 and 203 ms at most meanwhile. This is a standing cost of a heal and of a new machine: it must be there beforehand, and is in no number above. Only the second run measured it.

Answers that the client already had and that the new machine undid, as it goes on from the healthy point. Three new machines on each server, one after the other:

| Run | Server 1 | Server 2 | Server 3 |
|---|---|---|---|
| 53274648403 | 5,409, 7,334, 9,268 | 6,034, 7,946, 9,895 | 5,535, 7,456, 9,373 |
| 53276301380 | 5,629, 7,515, 9,400 | 5,615, 7,478, 9,347 | 19,040, 20,936, 22,834 |

They grow with the time since the healthy point. So they are highest where the search took six minutes, and would be lower with a newer point.

## When a restart is the better choice

When the clients can connect again and the program keeps nothing in its own memory, restart it: that is faster and simpler. A heal is for a program whose connections or memory must not be lost.

## What this does not show

- The certificate is good for the same process only. After a restart its memory is elsewhere. Then the heal did not cure the copy it practises on, so the machine itself was not written to. A new search is needed.
- A restart loses what the restarted program holds. Here Envoy holds only connections, and the values are in Redis. So "20 of 20" says nothing for or against a restart of a program that holds its own values.
- Redis saves nothing to the disk in this machine. One that does would keep more when the whole machine is started again.
- The client runs inside the machine and connects again at once. Others may take longer. That its connection ends when it must go to a new machine is the nature of that way, not a finding.
- One bug, one program, one machine size. The bug is real. We set it off on purpose.
- These two runs did not check by process and start time that the Envoy that answered after a restart was the new one. By the code it must be: the old one is stuck and lets nobody new in.
- The mistake in the test of the first run: after the refused certificate Envoy was still stuck, and the test asked through Envoy whether its new values were stored. So it stopped before it had stopped the machine.
