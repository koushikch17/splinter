# A client outside the machine, while the machine is healed

A client outside the machine, in another network namespace of the same server, kept its one TCP connection through a public port of virtax while the machine was healed 6 times. No answer was missing and none came twice, on 6 of 6 servers in two runs. The second run is red on one server all the same, because a control did not hold there (below).

First run: [53275014041](https://github.com/koushikch17/splinter/actions/runs/53275014041), commit 2f10e9b, green on 3 of 3. Second run: [53275975545](https://github.com/koushikch17/splinter/actions/runs/53275975545), commit 250b3c5, green on 2 and red on 1. Each server was a new one of GitHub with 4 processors. virtax's programs have our changes, and the kernel module is virtax's own (0.1.30). The test is [`proof/outside.py`](../../proof/outside.py).

## What was done

- The machine has Envoy in front of Redis, a network card on a virtax network, and a public port made with `vx port`. The client's calls go over the card that virtax was given, through the ingress node and the worker, to the machine's own card.
- The client opens one connection. It asks the next question 10 ms after each answer while the two points are taken, and 1 ms after each answer from then on.
- Each answer holds the question's number, Redis's own count of the questions, and a mark that tells the machine from its copies.
- Envoy issue 50320 is set off and `splinter find` looks for the word once. Then the machine is healed, and five times more the bug is set off and healed. Each heal is first tried on a fresh copy.

## The first run

| | Server 1 | Server 2 | Server 3 |
|---|---|---|---|
| Processor | AMD EPYC 7763 | AMD EPYC 9V74 | Intel Xeon 6975P-C |
| Heals done | 6 of 6 | 6 of 6 | 6 of 6 |
| Heals refused | 0 | 0 | 0 |
| Answers over the one connection | 82,816 | 78,841 | 82,274 |
| Missing / twice / counted wrong by Redis | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| TCP segments the client sent again | 0 | 0 | 0 |
| Machine held for the write of a heal | 0.9 to 1.0 ms | 0.7 to 1.3 ms | 0.6 to 0.9 ms |
| Copies seen, each alone on an empty network | 181 | 153 | 163 |
| **Longest wait for an answer, in ms** | **175.1** | **142.9** | **88.7** |
| before the points | 0.7 | 0.7 | 0.7 |
| two points taken, and the bug set off between them | 175.1 | 142.9 | 88.7 |
| search | 29.4 | 25.1 | 13.2 |
| heal 1 | 76.7 | 45.0 | 28.7 |
| heal 2 | 46.2 | 23.4 | 34.0 |
| heal 3 | 42.4 | 30.7 | 44.2 |
| heal 4 | 65.2 | 29.7 | 31.6 |
| heal 5 | 52.4 | 24.7 | 35.2 |
| heal 6 | 50.3 | 28.1 | 32.7 |
| between the heals | 1.4 | 1.6 | 1.4 |

## The second run

The test was stricter here: fewer than 5 heals are red in any case, and the control with the restart also looks at Envoy's process.

| | Server 1 | Server 2 | Server 3 |
|---|---|---|---|
| Result | green | green | **red: the restart control** |
| Processor | AMD EPYC 9V74 | AMD EPYC 9V74 | AMD EPYC 9V74 |
| Heals done | 6 of 6 | 6 of 6 | 6 of 6 |
| Heals refused | 0 | 0 | 0 |
| Answers over the one connection | 78,892 | 104,281 | 108,985 |
| Missing / twice / counted wrong by Redis | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| TCP segments the client sent again | 0 | 0 | 0 |
| Machine held for the write of a heal | 0.7 to 0.9 ms | 0.7 to 1.0 ms | 0.7 to 0.8 ms |
| Copies seen, each alone on an empty network | 160 | 170 | 347 |
| **Longest wait for an answer, in ms** | **129.4** | **118.9** | **138.4** |
| before the points | 0.6 | 0.6 | 0.7 |
| two points taken, and the bug set off between them | 129.4 | 118.9 | 138.4 |
| search | 34.2 | 27.9 | 42.1 |
| heal 1 | 48.3 | 39.9 | 39.9 |
| heal 2 | 35.6 | 38.8 | 28.6 |
| heal 3 | 36.1 | 23.4 | 29.4 |
| heal 4 | 28.8 | 23.3 | 36.9 |
| heal 5 | 29.3 | 34.6 | 30.5 |
| heal 6 | 37.0 | 33.3 | 31.5 |
| between the heals | 3.5 | 1.6 | 1.6 |

**Why server 3 is red.** The client lost its connection when Envoy was started again, as it should. But the test then still saw the old process id (17; on the other two servers the new one was 323). The test looked once, right after the first answer that came after the order to end. That answer can still be one of the old Envoy on its way out, and this is the likely cause. The log does not prove it, as the test did not write down when the process began. Since then the test waits up to 30 seconds for an Envoy that began later than the one before, and is red when none comes. That change has not run yet.

## How to read both tables

On each of the 6 servers the longest wait came in the phase in which the two points were taken. The log does not say which step of that phase it was. A "heal" phase is everything from the bug (in heal 1, from the end of the search) to the healthy machine, with the point for the rehearsal in it. So its longest wait is not the time of the write, which is in the row "held".

Linux's table of the client's connections had one line at the end, with the port number the client began with. No answer had an older mark than one before it, so none came from a copy. The programs in the machine were the same, and Envoy's count was exact again: with two clients connected it let in 48 more, of 50.

## Two controls, on each server

- A copy of the healthy point was put on the machine's network on purpose and given a public port. Its answer had mark 1 where the machine had mark 9, and count 3 (on one server 5) for question 1. So the test does notice an answer of a copy.
- Envoy was started again in the machine. The client lost its connection on all 6 servers. On one of them the test could not show that a new Envoy was there, and is red. Where it held, it shows that the connection depends on that one Envoy.

## What this does not show

- The client is in another network namespace of the same server. There is no other Linux, no cable and no switch between it and the machine, and nothing here lost or delayed a packet.
- One program, one bug, one client that asks one question at a time, and 6 heals on each server.
- The connection was open before the bug came. While the machine is sick, Envoy lets no new client in. Those calls are not in the table.
- The bug was set off by the test.
- The search ran once on each server. The later heals used the word it had found, in the same process.
