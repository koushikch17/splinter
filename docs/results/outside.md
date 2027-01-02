# A client outside the machine, while the machine is healed

A client outside the machine, in another network namespace of the same server, kept its one TCP connection through a public port of virtax while the machine was healed 6 times. On 9 of 9 servers no answer was missing and none came twice: 784,158 answers and 54 heals in all. One of the 9 is red all the same, because a control did not hold there.

The test is [`proof/outside.py`](../../proof/outside.py). virtax's programs have our changes, and the kernel module is virtax's own (0.1.30). Each server was a new one of GitHub with 4 processors.

| Run | Commit | Result |
|---|---|---|
| A: [53275014041](https://github.com/koushikch17/splinter/actions/runs/53275014041) | 2f10e9b | 3 of 3 green |
| B: [53275975545](https://github.com/koushikch17/splinter/actions/runs/53275975545) | 250b3c5 | 2 green, 1 red |
| C: [53282055481](https://github.com/koushikch17/splinter/actions/runs/53282055481) | 800e595 | 3 of 3 green |

## What was done

- The machine has Envoy in front of Redis, a network card on a virtax network, and a public port made with `vx port`. The client's calls go over the card that virtax was given, through the ingress node and the worker, to the machine's own card.
- The client opens one connection. It asks the next question 10 ms after each answer while the two points are taken, and 1 ms after each answer from then on.
- A point is a snapshot of the machine with its memory. Splinter needs one from before the bug and one from after it.
- Each answer holds the question's number, Redis's own count of the questions, and a mark that tells the machine from its copies.
- Envoy issue 50320 is set off and `splinter find` looks for the word once. Then the machine is healed, and five times more the bug is set off and healed. Each heal is first tried on a fresh copy.

## What came out

Waits are the longest for one answer, in ms.

| Server | Processor | Heals | Answers | Missing / twice | Wait, two points | Wait, search | Wait, heals | Held for a heal's write, ms | Copies seen |
|---|---|---|---|---|---|---|---|---|---|
| A1 | AMD EPYC 7763 | 6 of 6 | 82,816 | 0 / 0 | 175.1 | 29.4 | 76.7 | 0.9 to 1.0 | 181 |
| A2 | AMD EPYC 9V74 | 6 of 6 | 78,841 | 0 / 0 | 142.9 | 25.1 | 45.0 | 0.7 to 1.3 | 153 |
| A3 | Intel Xeon 6975P-C | 6 of 6 | 82,274 | 0 / 0 | 88.7 | 13.2 | 44.2 | 0.6 to 0.9 | 163 |
| B1 | AMD EPYC 9V74 | 6 of 6 | 78,892 | 0 / 0 | 129.4 | 34.2 | 48.3 | 0.7 to 0.9 | 160 |
| B2 | AMD EPYC 9V74 | 6 of 6 | 104,281 | 0 / 0 | 118.9 | 27.9 | 39.9 | 0.7 to 1.0 | 170 |
| B3, **red** | AMD EPYC 9V74 | 6 of 6 | 108,985 | 0 / 0 | 138.4 | 42.1 | 39.9 | 0.7 to 0.8 | 347 |
| C1 | AMD EPYC 7763 | 6 of 6 | 84,100 | 0 / 0 | 165.2 | 31.9 | 50.6 | 0.9 to 1.0 | 169 |
| C2 | Intel Xeon 8573C | 6 of 6 | 76,084 | 0 / 0 | 138.2 | 21.3 | 45.6 | 0.8 to 1.2 | 142 |
| C3 | AMD EPYC 7763 | 6 of 6 | 87,885 | 0 / 0 | **207.0** | 24.9 | **80.1** | 0.9 to 1.1 | 187 |

- **The longest wait of all was 207.0 ms.** It came while the two points were taken and the bug was set off between them. That phase had the longest wait on each server. The log does not say which step of it took so long.
- **The longest wait during a heal was 80.1 ms.** A heal here is everything from the bug to the healthy machine, with the point for the rehearsal in it. In the first heal it begins at the end of the search.
- No heal was refused, and the client sent no TCP segment again. Redis counted each question once.
- Linux's table of the client's connections had one line at the end, with the port number the client began with.
- No answer came from a copy. Each copy had one card, on an empty network of its own.
- Envoy's count was exact again: with two clients connected it let in 48 more, of 50. The programs in the machine were the same.

## Two controls, on each server

- **A copy that can be reached.** A copy of the healthy point was put on the machine's network on purpose and given a public port. Its answer had an older mark and a wrong count, on 9 of 9. So the test does notice an answer of a copy.
- **Envoy is started again.** The client lost its connection, on 9 of 9. So the connection does depend on that one Envoy.

**Why B3 is red.** Run B also asked for a new process id of Envoy after the restart, and on B3 the test still saw the old one. It looked once, right after the first answer that came after the order to end. The old Envoy can still give that answer on its way out. This is the likely cause, but the log of B3 does not prove it. In run C the test waits up to 30 seconds for an Envoy that began later than the one before, and is red when none comes. It came on 3 of 3.

## What this does not show

- The client is on the same server. There is no other Linux, no cable and no switch between it and the machine, and nothing here lost or delayed a packet.
- One program, one bug that the test sets off, one client that asks one question at a time, and 6 heals on each server.
- The connection was open before the bug came. While the machine is sick, Envoy lets no new client in. Those calls are not in the table.
- The search ran once on each server. The later heals used the word it had found, in the same process.
