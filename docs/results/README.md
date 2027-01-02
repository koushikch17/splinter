# Results of single tests

Each page tells of one question: what was done, what came out, every run with the red ones, and what it does not show. All of it ran on new GitHub servers, which are virtual machines. The bugs were set off by us, the bad code and the faults in memcached were planted, and the failed page was simulated. The results of the whole are in [docs/proof.md](../proof.md).

| Question | What came out | What went badly, or is not shown | Runs |
|---|---|---|---|
| [Can a stranger start it with one command?](start.md) | Yes on GitHub's servers. Installation and demo took 3 to 4 minutes, and in the last run nothing was left after `--remove` | Two runs were red: `--remove` stopped half way in the first and left files in the second | [red](https://github.com/koushikch17/splinter/actions/runs/53275596367), [red](https://github.com/koushikch17/splinter/actions/runs/53276669904), [green](https://github.com/koushikch17/splinter/actions/runs/53277761970) |
| [Why not just restart?](restart.md) | The heal kept the client's connection each time: 9 of 9 with a search, 27 of 27 without one. Every restart ended it | **A restart of Envoy is much faster:** 0.1 to 0.8 s. A search and heal took 45 to 58 s on eight servers and **366 s** on the ninth. After a restart the word that was found is of no use | [red](https://github.com/koushikch17/splinter/actions/runs/53274648403), [green](https://github.com/koushikch17/splinter/actions/runs/53276301380), [green](https://github.com/koushikch17/splinter/actions/runs/53280078741) |
| [Does the search work in a program it never saw?](blind.md) | 3 of 7 faults that a seed drew in memcached were found and healed | **4 of 7 were not solved.** An eighth server drew no valid fault. memcached is much like Redis, which the search knew | [the one run](https://github.com/koushikch17/splinter/actions/runs/53279044613) |
| [Does a client outside the machine keep its connection?](outside.md) | Yes, on 9 of 9 servers: 54 heals, 784,158 answers, none missing and none twice. The longest wait was 207 ms | The client is on the same server, in another network namespace. One of the 9 servers is red, as a control did not hold there | [green](https://github.com/koushikch17/splinter/actions/runs/53275014041), [red](https://github.com/koushikch17/splinter/actions/runs/53275975545), [green](https://github.com/koushikch17/splinter/actions/runs/53282055481) |

## Run one again

Fork the repository, open Actions, choose `result-start`, `result-restart`, `result-blind` or `result-outside`, and press "Run workflow". None of them starts by itself. All but the first build virtax with our patches, which takes a while the first time. We have not pressed these buttons: the runs above were started by a push, from the same files under other names.

`result-blind` takes its seed from the commit that runs. So it draws other faults than the run told of here, whose commit is `70880cd6`.
