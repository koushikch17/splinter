# A longer trial: `attach --watch`

`attach --watch MINUTES` lets the new code answer on trial for MINUTES more, with every page it hands out compared. At a wrong page the old code comes back by itself. The repair of failed pages starts only when the watch has ended. Without `--watch` attach is as before: a trial of ten seconds.

The bad code in these tests is planted. In one place our module takes the page next door, once in so many pages that it looks up for reading. Five machines compare their memory all the time, and copies of them start, are compared and end. When the first ten seconds catch the code, it is attached again, up to eight times. The test is `proof/watch.py`.

## First run: wrong once in 100,000 pages

Run [53275450013](https://github.com/koushikch17/splinter/actions/runs/53275450013), new servers with 4 processors, virtax as it is released.

| Server | What happened |
|---|---|
| `--watch` | The ten seconds caught the code twice, after 7.5 and 5.1 seconds on trial. The third time it got through, and was caught after 12.5 seconds on trial (14 seconds after the command) and 267,488 faults. The old code came back by itself, and no machine found a wrong byte. Then right code was watched for two minutes: 331,058 pages compared, none wrong, and it was kept with the repair on |
| Plain attach, no `--watch` | **The ten seconds caught the code 8 of 8 times**, after 1.0, 5.9, 2.8, 4.2, 9.2, 7.0, 6.3 and 6.6 seconds on trial. The job is red: it was made to show what happens to code that gets through, and none did |
| `--watch`, and attach.py killed once it watches | The ten seconds caught it once. The second time it got through, and was caught after 26.5 seconds on trial and 521,358 faults. The old code came back with nobody there, and no machine found a wrong byte |
| `module/attach/test_attach.py` | Attach without `--watch`, as before: all good, 23 times on, 21 times off, 200 of 200 failed pages rebuilt |

12.5 seconds is hardly longer than the plain ten. A little luck more, and the plain trial would have caught it too. So under this load the plain trial is good at code that is wrong so often, and this run does not show that a longer one is needed.

Why ten seconds saw so much: the server with attach.py killed answered about 19,700 faults a second. That traffic came from the machines and above all, it seems, from the copies that start and end beside them: on the first server, with no copies, attach.py's 64 MiB each second and the five machines together gave only about 2,500 compared pages a second. We did not count the copies apart. attach.py asks a machine for its pages in the plain trial only when none was compared in the first five seconds, and that cannot have been so where code was caught before. A server with quiet machines sees far fewer pages in ten seconds.

The five machines compared their memory 1,234 times a minute on virtax's own code, 1,223 while watched and 1,234 with the repair on. They rest between two looks, so this says little about the cost.

How many pages were compared until each catch was not written down in this run. The test does so now.

## Second run: wrong once in a million pages

Not made yet. The rate was chosen before it, from the first run: the ten catches that we had read then came in 71 seconds on trial, so one in about 7 seconds. Ten times as rare is one in about 71 seconds. Then about 87 of 100 attaches should get through ten seconds, and nearly all should be caught within 12 minutes. Ten catches are few: the real time between two may be half or twice that.

## What it does not show

- A quiet machine asks for few pages; the watch only sees pages that are asked for. So attach.py takes 64 MiB of a machine out of sight each second while it watches, and the machine asks again.
- A page that a machine already owns is not compared when it writes there.
- After the watch the code is kept, and the old code does not come back by itself any more.
- While every page is compared, memory faults are answered at 67.9 % of the speed of virtax's own module (run [53240742267](https://github.com/koushikch17/splinter/actions/runs/53240742267), from before this work, without the 64 MiB each second).
- During the watch a failed page is not rebuilt.
