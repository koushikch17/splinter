# A search in less time: `--quick`

`splinter find --quick` and `splinter demo --quick`. It is off unless asked for, and without it the old search runs as before.

In 238 pairs of points of Envoy's bug, both ways found the same word each time. The median went from 43.6 to 31.2 seconds and the worst from 383.6 to 112.3. That is run 3 below. Run 1 was made with an earlier order, and there one pair went much worse with `--quick`.

## What it does
Most of a search was waiting for copies that are dead: each one holds its place until the health check gives up.
- A copy that is silent for 1 second gives its place to the next one. It is still waited for, to the same limit.
- Once a group cures, the other copies are not waited for. The word in that group is looked for in one round, and the halves are tried when that does not hold.
- The groups of the first step that killed something are split at once, page by page, before any group that stayed sick is asked again. Not yet in the first run below.
- The two memories are read at once, and the 24 copies of the proof run as one batch. The proof asks the same as before.

## What decides, written before run 3
Run 3 is made to meet hard pairs: 9 servers, and on each as many pairs as begin within 45 minutes. Each pair is searched once in each way with 4 at once, and the two ways take turns in going first. A pair is hard when either search takes more than 250 machines.

`--quick` goes in as an option that is off by default only if all of this holds:
1. In every pair both ways find the same word, and the proof holds.
2. Of the hard pairs, the worst time with `--quick` is not above the worst as it always was.
3. Of the hard pairs, the sum of the times with `--quick` is not above the sum as it always was.

Otherwise it stays out. It also stays out when no hard pair comes, as nothing is decided then. A round whose machine does not start has no search in it: it is named and left out. A round with only one of its two searches counts as failed. Runs 1 and 2 do not count for this. `python3 proof/fast.py --sum LOG...` applies the rule to the logs.

## Run 1
GitHub servers with 4 processors, Envoy issue 50320, commit 28c1e9c, [run 53277459932](https://github.com/koushikch17/splinter/actions/runs/53277459932). Each round is a new machine and a new pair of points, and every set searches the same pair. Seconds are those of the whole `find`, from the two points to the certificate.

| Server | Set | Seconds of each of five searches | Median | Worst | Machines: median, most |
|---|---|---|---|---|---|
| 1 | as it always was, 4 at once | 32.5 46.6 33.2 37.7 49.0 | 37.7 | 49.0 | 126, 137 |
| 1 | `--quick`, 4 at once | 25.0 26.5 23.6 27.3 26.9 | 26.5 | 27.3 | 111, 124 |
| 1 | `--quick`, 6 at once | 20.7 23.3 20.0 19.6 24.5 | 20.7 | 24.5 | 111, 123 |
| 2 | as it always was, 4 at once | 38.8 46.7 54.5 45.5 46.2 | 46.2 | 54.5 | 125, 156 |
| 2 | `--quick`, 4 at once | 26.9 36.5 31.4 68.9 34.4 | 34.4 | 68.9 | 111, 259 |
| 2 | `--quick`, 6 at once | 33.3 35.1 28.9 48.8 33.5 | 33.5 | 48.8 | 110, 180 |
| 3 | as it always was, 4 at once | 39.9 **113.5** 40.2 39.9 44.0 | 40.2 | 113.5 | 123, 360 |
| 3 | `--quick`, 4 at once, no silent copies besides | 33.4 **293.1** 34.1 34.4 38.4 | 34.4 | 293.1 | 117, 900 |
| 3 | `--quick`, 4 at once, 16 silent copies besides | 26.3 **232.6** 25.5 27.3 30.6 | 27.3 | 232.6 | 101, 886 |

`--quick` lets 2 silent copies for each one at work be waited for besides, when no other number is given: 8 on servers 1 and 2.

Only the sets with 4 at once compare the two ways. With 6 at once there is also more at a time.

In all fifteen rounds every set found the same word, and the word was proved both ways.

`--quick` was slower in two rounds of these fifteen:
- Server 3, round 2, in bold: 293.1 and 232.6 seconds against 113.5. All three searches asked the same groups in the same order up to there. In the old search a group of the second step cured. Both quick ones asked that group too, and it did not cure. They then went through all later steps. Why it did not cure is not known: the log of that run does not say what the copies answered.
- Server 2, round 4: 68.9 seconds against 45.5, with 259 machines against 125, for `--quick` with 4 at once. With 6 at once it took 48.8. The same may have happened there. It may also be that in that commit a question could be overtaken by later ones again and again while it waited for a place.

Changed since then, and tested on made-up memories only: the order is kept, and the groups that killed something are split early, so that one group that does not cure costs less. On 40 made-up pairs that took 8083 machines in all, against 12813 in the old order, and 421 against 1280 in the worst case. 5 of the 40 took more than in the old order, by 38 at most. `proof/fast.py` now asks a group that cured in one search only 16 times more in each way.

In the same run `mixed/test_virtax_runner.py --quick` failed in 4 checks: a question with the number 0 was taken for one that nobody needs. The search counts from 1.

## Run 2, with these changes
Commit f5f74a7, [run 53280723653](https://github.com/koushikch17/splinter/actions/runs/53280723653), three other servers of the same kind, ten pairs on each, 4 at once both ways. The seconds stand in the order of the pairs.

| Server | Set | Seconds of each of ten searches | Median | Worst | Machines: median, most |
|---|---|---|---|---|---|
| 1 | as it always was | 44.2 51.0 41.1 40.0 34.8 41.9 46.4 29.7 52.1 45.2 | 43.0 | 52.1 | 124, 147 |
| 1 | `--quick` | 34.6 34.4 31.9 29.1 24.0 31.3 34.9 21.2 38.7 37.3 | 33.1 | 38.7 | 118, 139 |
| 2 | as it always was | 36.6 40.7 35.5 34.1 45.1 48.9 45.3 37.5 45.9 38.3 | 39.5 | 48.9 | 124, 135 |
| 2 | `--quick` | 26.3 25.7 22.8 25.3 29.4 30.2 25.9 30.3 26.1 32.0 | 26.2 | 32.0 | 118, 129 |
| 3 | as it always was | 27.9 27.9 28.0 33.9 31.8 39.8 35.1 35.3 34.9 32.2 | 33.0 | 39.8 | 123, 133 |
| 3 | `--quick` | 19.3 17.3 19.2 25.2 23.5 24.1 23.5 23.0 25.9 20.7 | 23.2 | 25.9 | 117, 128 |

- In all 30 pairs both ways found the same word, and `--quick` was faster in each.
- Of 2741 questions asked in both ways, 9 were void only with `--quick` and 8 only as it always was. None was sick in one and healthy in the other.
- `mixed/test_virtax_runner.py` passed without and with `--quick`.
- No pair was hard: the most machines for one search were 147. So this run does not say whether the slow rounds of run 1 are repaired.

## Run 3: the one that decides
Commit 14f6666, [run 53283926022](https://github.com/koushikch17/splinter/actions/runs/53283926022), nine other servers with 4 processors, 238 pairs, 4 at once both ways. The search was not changed after run 2. All nine jobs are green.

| Server | Pairs | As it always was: median | Worst | `--quick`: median | Worst |
|---|---|---|---|---|---|
| 1 | 24 | 49.9 | 66.8 | 37.6 | 45.2 |
| 2 | 22 | 46.2 | 279.2 | 33.7 | 76.7 |
| 3 | 30 | 41.4 | 53.5 | 28.4 | 46.0 |
| 4 | 24 | 47.4 | 113.2 | 37.9 | 112.3 |
| 5 | 22 | 46.6 | 383.6 | 34.5 | 107.1 |
| 6 | 34 | 33.8 | 48.7 | 22.9 | 29.0 |
| 7 | 26 | 41.5 | 79.9 | 30.5 | 69.5 |
| 8 | 30 | 40.2 | 54.5 | 27.6 | 37.2 |
| 9 | 26 | 43.6 | 62.7 | 35.7 | 46.9 |

All six hard pairs, in seconds and machines:

| Server, pair | As it always was | `--quick` | First |
|---|---|---|---|
| 2, 1 | 90.5 s, 296 | 57.7 s, 253 | as it always was |
| 2, 7 | 79.0 s, 256 | 51.1 s, 193 | as it always was |
| 2, 16 | 279.2 s, 787 | 76.7 s, 277 | `--quick` |
| 4, 3 | 113.2 s, 352 | 112.3 s, **409** | as it always was |
| 5, 2 | 383.6 s, 1091 | 61.9 s, 241 | `--quick` |
| 5, 16 | 162.5 s, 447 | 107.1 s, 352 | `--quick` |
| Worst | 383.6 s | 112.3 s | |
| Sum | 1108.0 s | 466.8 s | |

The rule, point by point:
1. Both ways found the same word in 238 of 238 pairs, and each proof held.
2. Over the hard pairs the worst with `--quick` is 112.3 s, not above 383.6 s.
3. Over the hard pairs the sum with `--quick` is 466.8 s, not above 1108.0 s.

So it goes in, off by default.

- On server 4, pair 3, the two were about equal, and `--quick` needed more machines for it.
- `--quick` was the faster one in every pair. Which way went first made no difference to that: the medians were 43.0 and 30.9 s where the old way went first, and 44.0 and 32.2 s where `--quick` did.
- Of 23,147 questions asked in both ways, 70 were void only with `--quick` and 66 only as it always was. None was sick in one and healthy in the other.
- The pair of run 1 with 113.5 against 293.1 and 232.6 seconds stays as it is written there. It was one pair, made with the earlier order. A group that cures in one way and not in the other did not come again in runs 2 and 3, so its cause is still not known.

## A stop that did not end the runner

In run 53290216488 the test of the runner with `--quick` was red: 60 s after a SIGTERM the runner had not ended. In run 53280723653 the same test was green.

What fits: Linux gives a signal to one thread of a program. If that is not the main thread, Python only notes it, and the main thread goes on waiting for the next question, which never comes. With real pipes and a made-up virtax, a signal that was noted without waking the main thread left the old runner there, 5 of 5 times, once of them without `--quick`: the reading of questions was the same in both. That log does not show which thread got the signal, so this is not proved for that run.

Now a signal also writes into a pipe that the main thread waits for, and a stop is looked at between questions. In the same made-up setting the runner ended in 80 of 80 stops, 20 of them without `--quick`, and left no machine, disk or file. `mixed/test_signal.py` tries the signal alone on Linux, and `mixed/test_virtax_runner.py --stops MINUTES` stops the runner on virtax again and again. Neither has run yet.

## Known limits
- Up to three times as many copies exist at once: those at work, and two silent ones for each.
- With `--quick`, Ctrl-C or another stop while the two memories are read waits until both are read. Without it the runner stops at once, as before.

## What it does not show
- Only one bug, Envoy issue 50320. In 275 of the 283 pairs of the three runs the old search found the word in its first step.
- Only GitHub's servers with 4 processors. How much is gained with more is not measured.
- Not the slow cases of the second bug (one search in seven, 18 to 35 minutes).
- Most of a minute is still not "at once": a restart of Envoy takes less than a second, see [restart.md](restart.md).

To run it again: the workflow `result-fast`, or `proof/run.sh proof/fast.py` on a server that has virtax with our patches.
