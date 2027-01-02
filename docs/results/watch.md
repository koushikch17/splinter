# A longer trial: `attach --watch`

`attach --watch MINUTES` lets the new code answer on trial for MINUTES more, with every page it hands out compared. At a wrong page the old code comes back by itself. The repair of failed pages starts only when the watch has ended. Without `--watch` attach is as before: a trial of ten seconds.

The bad code in these tests is planted. In one place our module takes the page next door, once in so many pages that it looks up for reading. Five machines compare their memory all the time, and copies of them start, are compared and end. When the first ten seconds catch the code, it is attached again, up to eight times. So every case below that goes past ten seconds is a chosen one, and the table says how many were caught before. The test is `proof/watch.py`. It calls `module/attach/attach.py on --watch` directly. `splinter attach --watch` only passes the option on to that, and neither of the two runs below used it. It ran once by itself since, with right code, on one server of run [53287811875](https://github.com/koushikch17/splinter/actions/runs/53287811875) ([`proof/command.py`](../../proof/command.py)): `splinter attach --watch 1` compared 161,602 pages, none was wrong, `status` said so, `splinter detach` took it out, and no machine noticed.

## Both runs

New servers with virtax as it is released. Run 1 is [53275450013](https://github.com/koushikch17/splinter/actions/runs/53275450013), commit 44fb3e6. Run 2 is [53282742901](https://github.com/koushikch17/splinter/actions/runs/53282742901), commit 552c856, green on all 10 servers. Seconds are counted from the command `attach`, which needs one or two before the trial begins.

| Run | Planted to be wrong once in so many pages | Server | Caught in the first ten seconds | Then | Machines or copies with wrong bytes | Old code back by itself |
|---|---|---|---|---|---|---|
| 1 | 100,000 | plain attach | **8 of 8 attaches** | nothing got through, so the job is red | not looked at | yes, 8 times |
| 1 | 100,000 | `--watch` | 2 of 3 | caught after 14 s, 267,488 faults | none | yes |
| 1 | 100,000 | `--watch`, attach.py killed | 1 of 2 | caught after 29 s, 521,358 faults | none | yes |
| 2 | 1,000,000 | `--watch` | 0 of 1 | caught after 34 s, 863,419 pages compared | none | yes |
| 2 | 1,000,000 | `--watch` | 0 of 1 | caught after 226 s, 5,314,379 pages | none | yes |
| 2 | 1,000,000 | `--watch` | 1 of 2 | caught after 517 s, 11,374,661 pages | none | yes |
| 2 | 1,000,000 | `--watch` | 0 of 1 | caught after 150 s, 3,748,134 pages | none | yes |
| 2 | 1,000,000 | `--watch`, attach.py killed | 0 of 1 | caught after 27 s, 634,786 pages | none | yes |
| 2 | 1,000,000 | control: `--watch`, but nothing is compared after ten seconds | 0 of 1 | not caught | found by a running machine after 34 s, 1,101,281 faults | no |
| 2 | 1,000,000 | the same control | 0 of 1 | not caught | found by a fresh copy after 185 s, 2,476,500 faults | no |
| 2 | 1,000,000 | the same control | 0 of 1 | not caught | found by a fresh copy after 246 s, 4,928,517 faults | no |
| 2 | 1,000,000 | plain attach | 0 of 1 | kept | found by a fresh copy after 399 s, 10,937,706 faults | no |

- **Code planted to be wrong once in 100,000 pages:** under this load the plain ten seconds are good at it. They caught it 8 of 8 times on the server with plain attach, and 11 of 13 times on all three. The one that the watch caught after 14 s was hardly past the plain ten. Run 1 does not show that a longer trial is needed.
- **Code planted to be wrong once in a million pages:** the plain ten seconds caught it once in ten attaches, over all nine servers of run 2. The watch then caught it 5 of 5 times, and no machine found a wrong byte. That is one kind of planted fault under heavy load, and no more. Where nobody compared, wrong bytes were found 4 of 4 times: once by a machine that had been running all along (a control), and three times by a copy that had just started (two controls and plain attach).
- **Right code** was watched for two minutes on five servers, one in run 1 and four in run 2. It was kept each time, with 326,208 to 335,211 pages compared and none wrong.
- **Attach without `--watch`** is as before: `module/attach/test_attach.py` was all good in both runs, 23 times on, 21 times off, 200 of 200 failed pages rebuilt in each.

The rate for run 2 was chosen before it, from the two jobs of run 1 that were back by then, and not changed after it: ten catches in 71 seconds on trial, so ten times as rare should be one in about 71 seconds. It came to six catches in about 995 seconds on trial, one in about 166. That counts all ten attaches: 955 seconds in the six that ended with a catch, and ten in each of the four that did not. The six compared 22.1 million pages, so there was one catch in about 3.7 million. The other four are not in that number: one of them compared 306,318 pages, and for three the test did not print it. A page that holds the same bytes as its neighbour is no mistake when the two are mixed up, and pages for writing are not touched, so the code was wrong less often than it was planted to be.

## Two repairs since

`nohup` did not keep a watch alive when the connection broke, although the text of attach.py said so. The first run of [`proof/edges/edges.sh`](../../proof/edges/edges.sh) on a server showed it, and is red: [53286874149](https://github.com/koushikch17/splinter/actions/runs/53286874149). And, as we read in the code, `--watch` on a server where our code was kept before watched nothing and did not say so. Now `nohup` holds, and in the other case it refuses and says why: [53287967565](https://github.com/koushikch17/splinter/actions/runs/53287967565). That run also killed attach.py with `kill -9` while right code was watched. Nobody was there to confirm the code, and virtax's own came back by itself 120 s after the start, as it should with one minute of watching.

## What it does not show

- It is a longer trial and no more. When it has ended the code is kept, and the old code does not come back by itself after that. Code that is wrong more seldom can get through it too.
- During the watch there is no repair: a page that fails then is not rebuilt. `splinter heal` refuses too until the watch has ended, as it does not heal while new code is on trial.
- A quiet machine asks for few pages; the watch only sees pages that are asked for. attach.py takes 64 MiB of a machine out of sight each second while it watches, so that the machine asks again. So pages come sooner than on a quiet server that is left alone. The control had this same traffic. Plain attach and the servers where attach.py was killed had not, so their times are not to be compared with the others.
- The copies that start and end all the time made the load heavier still. With them the watch compared about 22,000 to 26,000 pages a second. With the five machines and attach.py's own traffic alone it was about 2,500. On a server like that the same code would take far longer to be caught.
- The fault is one that we planted, of one kind, at two rates that we chose. Five catches in run 2 are few.
- A page that a machine already owns is not compared when it writes there.
- While every page is compared, memory faults are answered at 67.9 % of the speed of virtax's own module (run [53240742267](https://github.com/koushikch17/splinter/actions/runs/53240742267), from before this work, without the 64 MiB each second). The five machines compared their memory about as often while watched (1,213 to 1,227 times a minute) as on virtax's own code (1,216 to 1,241), but they rest between two looks, so this says little about the cost.
- How many pages were compared until each catch was not written down in run 1.
