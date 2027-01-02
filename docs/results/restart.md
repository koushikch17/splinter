# Heal against restart, measured

Why not just restart? For this bug a restart of Envoy is much faster. What only the heal kept is the connection of the client that was there.

One machine with Envoy in front of Redis gets Envoy's real bug ([issue 50320](../bugs.md#a-real-bug-envoy-issue-50320)) again and again, and each time another way back is taken. The clock starts when the machine is known to be sick, for all ways. Nobody has to notice or decide anything. The test is [`proof/restart.py`](../../proof/restart.py).

## The numbers so far

Two servers, run [53274648403](https://github.com/koushikch17/splinter/actions/runs/53274648403). **The run is red**: the start of the whole machine again was never measured. That was a mistake in the test, not in virtax (see below).

| Way back | Cured | Seconds until healthy | Values kept of 20 | The client's one connection |
|---|---|---|---|---|
| Search and heal | 2 of 2 | 45.2 and 57.9 | 20 | kept, 2 of 2 |
| Heal with the certificate that is there, **same process only** | 6 of 6 | 4.6 | 20 | kept, 6 of 6 |
| Envoy alone started again | 6 of 6 | 0.1 to 0.7 | 20, by design: Redis is another program and was not restarted | ended, 6 of 6 |
| The same certificate after that restart | 0 of 2, refused | | | kept, the machine was left sick |
| A new machine from the healthy point | 6 of 6 | 0.2 | 0 | ended, 6 of 6 |
| The whole machine stopped and started | not measured yet | | | |

- **Envoy's restart took 0.1 to 0.7 s. The heal took 45 to 58 s with the search, and 4.6 s without.**
- The client waited 64 to 626 ms for its next answer when Envoy was restarted, as it opened a new connection at once. In a heal it waited 58 to 83 ms at most, and 223 and 227 ms in the two with a search.
- The command `splinter heal` ends about 4.5 s after the machine is healthy, because it looks a second time.
- On the new machine 5409 to 9895 answers that the client already had were undone: it goes on from the healthy point.

## When a restart is the better choice

When the clients can connect again and the program keeps nothing in its own memory, restart it: that is faster and simpler. A heal is for a program whose connections or memory must not be lost.

## What this does not show

- A heal and a new machine need a point that was taken while all was well. That is a standing cost, and is in no number above. The first run did not measure it. The test prints it now.
- The certificate is good for the same process only. After a restart its memory is elsewhere. Then the heal did not cure the copy it practises on, so the machine itself was not written to. A new search is needed.
- A restart loses what the restarted program holds. Here Envoy holds only connections, and the values are in Redis. So "20 of 20" says nothing for or against a restart of a program that holds its own values.
- Redis saves nothing to the disk in this machine. One that does would keep more when the whole machine is started again.
- The client runs inside the machine and connects again at once. Others may take longer. That its connection ends when it must go to a new machine is the nature of that way, not a finding.
- One bug, one program, one machine size. The bug is real. We set it off on purpose.
- The mistake in the test: after the refused certificate Envoy was still stuck, and the test asked through Envoy whether its new values were stored. So it stopped before it had stopped the machine.
