# A search in less time: `--quick`

Off unless asked for. The old search runs without it, as before.

## What it does
Most of a search was waiting for copies that are dead: each one holds its place until the health check gives up.
- A copy that is silent for 1 second gives its place to the next one. It is still waited for, to the same limit.
- Once a group cures, the other copies are not waited for. The word in that group is looked for in one round, and the halves are tried when that does not hold.
- The groups of the first step that killed something are split at once, page by page, before any group that stayed sick is asked again. Not yet in the run below.
- The two memories are read at once, and the 24 copies of the proof run as one batch. The proof asks the same as before.

## Measured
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

## What it does not show
- Only one bug. In 14 of 15 pairs the old search found the word in its first step.
- Not the slow cases of the second bug (one in seven, 18 to 35 minutes).
- Not a server with more processors.
